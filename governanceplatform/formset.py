from functools import cached_property

from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet
from django.utils.translation import gettext_lazy as _

from .helpers import (
    user_in_group,
)


class CompanyUserInlineFormset(BaseInlineFormSet):
    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)

    @cached_property
    def requires_an_administrator(self) -> bool:
        return bool(self.user) and user_in_group(self.user, "RegulatorUser")

    def add_fields(self, form, index):
        super().add_fields(form, index)
        # Removing the only administrator is refused on saving (clean): its row says so when it is marked for
        # removal (theme: inline_delete_undo.html).
        is_saved_row = index is not None and index < self.initial_form_count()
        if self.requires_an_administrator and is_saved_row and form.instance.is_company_administrator:
            if sum(link.is_company_administrator for link in self.get_queryset()) == 1:
                form.unlink_message = _(
                    "This account will be removed from the operator when you save. It is the operator's only "
                    "administrator: saving is refused unless another account is made administrator in the same save."
                )

    def clean(self):
        super().clean()
        if not self.requires_an_administrator:
            return
        kept = [form for form in self.forms if form.cleaned_data and not form.cleaned_data.get("DELETE", False)]
        # Read from the database, not from the posted form count: an operator that has accounts keeps an
        # administrator, even when the save would remove them all. One with none, such as one created by mistake
        # whose unused accounts were deleted (#954), still has to be editable.
        has_accounts = self.get_queryset().exists() or bool(kept)
        if has_accounts and not any(form.cleaned_data.get("is_company_administrator") for form in kept):
            raise ValidationError(_("There must be at least one administrator user."))
