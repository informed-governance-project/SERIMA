"""Changing the email address of an account resets its password and 2FA (#888)."""

import datetime as dt
import re

import pytest
from django.contrib.admin.models import LogEntry
from django.core import mail
from django.test import Client
from django.utils import timezone, translation
from django_otp.plugins.otp_static.models import StaticDevice
from django_otp.plugins.otp_totp.models import TOTPDevice

from governanceplatform import forms, helpers
from governanceplatform.models import APIKey, User, UserSession

CHANGE_URL = "/admin/governanceplatform/user/{pk}/change/"
OLD_EMAIL = "reguser@reg1.lu"
NEW_EMAIL = "new.reguser@reg1.lu"
PASSWORD = "Old-password-123!"


@pytest.fixture
def target(populate_db):
    """A RegulatorUser of REG1 with a password, a 2FA device, an open session and an API key."""
    user = User.objects.get(email=OLD_EMAIL)
    user.set_password(PASSWORD)
    user.email_verified = True
    user.save()
    TOTPDevice.objects.create(user=user, name="phone", confirmed=True)
    Client().force_login(user)
    APIKey.issue(user=user, name="key", expires_at=timezone.now() + dt.timedelta(days=30))
    return user


@pytest.fixture
def regulator_admin(otp_client, populate_db):
    return otp_client(User.objects.get(email="regadmin@reg1.lu"))


def save_user(client, user, follow=False, **changes):
    data = {
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "phone_number": user.phone_number or "",
        "is_active": "on" if user.is_active else "",
        "_save": "Save",
    }
    data.update(changes)
    return client.post(CHANGE_URL.format(pk=user.pk), data, follow=follow)


@pytest.fixture
def changed(regulator_admin, target, django_capture_on_commit_callbacks):
    """The target's address changed by its RegulatorAdmin, with the emails sent on commit."""
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        response = save_user(regulator_admin, target, email=NEW_EMAIL)
    assert response.status_code == 302
    target.refresh_from_db()
    return target


@pytest.mark.django_db
def test_new_address_is_saved(changed):
    assert changed.email == NEW_EMAIL


@pytest.mark.django_db
def test_new_address_is_not_verified(changed):
    assert changed.email_verified is False


@pytest.mark.django_db
def test_old_password_no_longer_works(changed):
    assert not changed.check_password(PASSWORD)
    assert changed.has_usable_password()


@pytest.mark.django_db
def test_2fa_devices_are_removed(changed):
    assert not TOTPDevice.objects.filter(user=changed).exists()
    assert not StaticDevice.objects.filter(user=changed).exists()


@pytest.mark.django_db
def test_open_sessions_are_closed(changed):
    assert not UserSession.objects.filter(user=changed).exists()


@pytest.mark.django_db
def test_api_keys_are_revoked(changed):
    assert not APIKey.objects.filter(user=changed, revoked_at__isnull=True).exists()


@pytest.mark.django_db
def test_reset_link_is_sent_to_the_new_address(changed):
    reset_emails = [message for message in mail.outbox if NEW_EMAIL in message.to]
    assert len(reset_emails) == 1
    assert "/account/reset/" in reset_emails[0].body


@pytest.mark.django_db
def test_reset_email_says_an_administrator_changed_the_address(changed):
    reset_email = next(message for message in mail.outbox if NEW_EMAIL in message.to)

    assert "has been changed" in reset_email.subject
    assert "An administrator has changed the email address of your account" in reset_email.body
    assert "you requested a password reset" not in reset_email.body
    assert "contact@example.org" in reset_email.body


@pytest.mark.django_db
def test_reset_email_subject_is_in_the_platform_language(
    regulator_admin, target, django_capture_on_commit_callbacks, settings, monkeypatch
):
    """The administrator works in French, the platform's language is English."""
    settings.LANGUAGE_CODE = "en"
    regulator_admin.cookies[settings.LANGUAGE_COOKIE_NAME] = "fr"
    # Recorded at rendering rather than read from the email: the new strings have no translation yet.
    subject_languages = []
    render = forms.loader.render_to_string

    def recording_render(template_name, context=None, *args, **kwargs):
        if template_name == "registration/email_changed_reset_subject.txt":
            subject_languages.append(translation.get_language())
        return render(template_name, context, *args, **kwargs)

    monkeypatch.setattr(forms.loader, "render_to_string", recording_render)
    with django_capture_on_commit_callbacks(execute=True):
        save_user(regulator_admin, target, email=NEW_EMAIL)

    assert subject_languages == ["en"]


@pytest.mark.django_db
def test_reset_email_body_is_in_every_language(changed, monkeypatch):
    """A language whose translation is missing renders as English and is left out, so translate one here."""
    rendered_in = []
    render = helpers.render_to_string

    def fake_translation(template_name, context=None, *args, **kwargs):
        text = str(render(template_name, context, *args, **kwargs))
        if template_name == "registration/email_changed_reset_email.html":
            rendered_in.append(translation.get_language())
            if translation.get_language() == "fr":
                text = text.replace("An administrator has changed", "Un administrateur a modifié")
        return text

    monkeypatch.setattr(helpers, "render_to_string", fake_translation)
    form = forms.CustomPasswordResetForm({"email": changed.email}, require_captcha=False, body_in_all_languages=True)
    mail.outbox.clear()
    assert form.is_valid()
    form.save(
        email_template_name="registration/email_changed_reset_email.html",
        subject_template_name="registration/email_changed_reset_subject.txt",
        extra_email_context={"contact_email": "contact@example.org", "timeout_minutes": "30"},
        domain_override="serima.example",
    )

    sections = mail.outbox[0].body.split("\n\n----------\n\n")
    assert set(rendered_in) == {"en", "fr", "nl", "de"}
    assert sections[0].startswith("English (en)")
    assert any("Un administrateur a modifié" in section for section in sections)
    assert all("/account/reset/" in section for section in sections)


@pytest.mark.django_db
def test_notice_without_link_is_sent_to_the_old_address(changed):
    notices = [message for message in mail.outbox if OLD_EMAIL in message.bcc]
    assert len(notices) == 1
    assert "/account/reset/" not in notices[0].body


@pytest.mark.django_db
def test_notice_masks_the_new_address(changed):
    notice = next(message for message in mail.outbox if OLD_EMAIL in message.bcc)
    assert "n***@reg1.lu" in notice.body
    assert NEW_EMAIL not in notice.body


@pytest.mark.django_db
def test_change_is_logged(changed):
    assert LogEntry.objects.filter(
        object_id=str(changed.pk),
        change_message__contains=f"from {OLD_EMAIL} to {NEW_EMAIL}",
    ).exists()


@pytest.mark.django_db
def test_reset_link_verifies_the_new_address_again(changed):
    reset_email = next(message for message in mail.outbox if NEW_EMAIL in message.to)
    link = re.search(r"/account/reset/\S+/\S+/", reset_email.body).group(0)
    client = Client()
    # The first visit stores the token in session and redirects to the form, whose page sets
    # the CSRF cookie that an anonymous POST needs.
    form_url = client.get(link).url
    client.get(form_url)

    client.post(form_url, {"new_password1": "New-password-456!", "new_password2": "New-password-456!"})

    changed.refresh_from_db()
    assert changed.email_verified is True
    assert changed.check_password("New-password-456!")


@pytest.mark.django_db
def test_change_of_case_only_resets_nothing(regulator_admin, target, django_capture_on_commit_callbacks):
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        save_user(regulator_admin, target, email=OLD_EMAIL.upper())

    target.refresh_from_db()
    assert target.check_password(PASSWORD)
    assert target.email_verified is True
    assert TOTPDevice.objects.filter(user=target).exists()
    assert mail.outbox == []


@pytest.mark.django_db
def test_change_of_another_field_resets_nothing(regulator_admin, target, django_capture_on_commit_callbacks):
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        save_user(regulator_admin, target, phone_number="+352 123 456")

    target.refresh_from_db()
    assert target.check_password(PASSWORD)
    assert TOTPDevice.objects.filter(user=target).exists()
    assert mail.outbox == []


@pytest.mark.django_db
def test_change_form_warns_before_saving_a_new_address(regulator_admin, target):
    response = regulator_admin.get(CHANGE_URL.format(pk=target.pk))

    content = response.content.decode()
    assert 'id="account-email-change-confirm"' in content
    # The browser fills these in with the address typed, to show it before the reset link goes out.
    assert "data-new-email" in content
    assert "data-domain-warning" in content


# --- One's own account -----------------------------------------------------------------------


@pytest.mark.django_db
def test_own_address_is_read_only_in_the_admin(otp_client, target):
    client = otp_client(target)

    save_user(client, target, email=NEW_EMAIL)

    target.refresh_from_db()
    assert target.email == OLD_EMAIL
    assert target.check_password(PASSWORD)


@pytest.mark.django_db
def test_own_account_form_has_no_email_change_warning(otp_client, target):
    response = otp_client(target).get(CHANGE_URL.format(pk=target.pk))

    assert 'id="account-email-change-confirm"' not in response.content.decode()


@pytest.mark.django_db
def test_account_page_ignores_a_posted_address(otp_client, target):
    client = otp_client(target)

    client.post(
        "/account/edit/",
        {"first_name": "New", "last_name": target.last_name, "email": NEW_EMAIL, "role": "RegulatorUser"},
    )

    target.refresh_from_db()
    assert target.email == OLD_EMAIL
    assert target.first_name == "New"


@pytest.mark.django_db
def test_inactive_account_gets_no_reset_link(regulator_admin, target, django_capture_on_commit_callbacks):
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        response = save_user(regulator_admin, target, follow=True, email=NEW_EMAIL, is_active="")

    assert not [message for message in mail.outbox if NEW_EMAIL in message.to]
    assert any("no password reset link has been sent" in str(message) for message in response.context["messages"])


@pytest.mark.django_db
@pytest.mark.parametrize("email", ["reguser@reg1.lu", "regadmin@reg1.lu", "pa@pa.lu"])
def test_own_account_shows_the_email_once(otp_client, populate_db, email):
    me = User.objects.get(email=email)

    response = otp_client(me).get(CHANGE_URL.format(pk=me.pk))
    rows = [row for _, options in response.context["adminform"].fieldsets for row in options["fields"]]
    fields = [field for row in rows for field in (row if isinstance(row, tuple) else (row,))]

    assert fields.count("email") == 1
