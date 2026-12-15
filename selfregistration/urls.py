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
    path("procedures/<uuid:public_id>/deregistration/", views.request_deregistration, name="selfregistration_request_deregistration"),
    path("procedures/<uuid:public_id>/deregister/", views.deregister_operator, name="selfregistration_deregister_operator"),
    path("procedures/<uuid:public_id>/snapshot/", views.procedure_snapshot, name="selfregistration_snapshot"),
    path("procedures/<uuid:public_id>/register/", views.save_register, name="selfregistration_save_register"),
    path("export/", views.dashboard_export, name="selfregistration_export"),
    path("register-data/", views.register_data, name="selfregistration_register_data"),
    path("register-data/export/", views.register_export, name="selfregistration_register_export"),
]
