from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="selfregistration"),
    path("new-procedure/", views.new_procedure, name="selfregistration_new_procedure"),
    path("procedures/<uuid:public_id>/", views.procedure, name="selfregistration_procedure"),
    path("regulator/dashboard/", views.regulator_dashboard, name="selfregistration_regulator_dashboard"),
    path("regulator/register-data/", views.register_data, name="selfregistration_register_data"),
]
