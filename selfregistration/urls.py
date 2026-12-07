from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="selfregistration"),
    path("confirm-company/", views.confirm_company, name="selfregistration_confirm_company"),
    path("new-procedure/", views.new_procedure, name="selfregistration_new_procedure"),
    path("procedures/<uuid:public_id>/", views.procedure, name="selfregistration_procedure"),
    path("procedures/<uuid:public_id>/delete/", views.delete_procedure, name="selfregistration_delete_procedure"),
    path("procedures/<uuid:public_id>/new-version/", views.new_version, name="selfregistration_new_version"),
    path("procedures/<uuid:public_id>/versions/", views.procedure_versions, name="selfregistration_versions"),
    path("procedures/<uuid:public_id>/snapshot/", views.procedure_snapshot, name="selfregistration_snapshot"),
    path("regulator/dashboard/", views.regulator_dashboard, name="selfregistration_regulator_dashboard"),
    path("regulator/register-data/", views.register_data, name="selfregistration_register_data"),
]
