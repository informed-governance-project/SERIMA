from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="selfregistration"),
    path("new-procedure/", views.new_procedure, name="selfregistration_new_procedure"),
    path("procedures/<uuid:public_id>/", views.procedure, name="selfregistration_procedure"),
]
