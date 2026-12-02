"""
URL configuration for SERIMA project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.urls import path

from governanceplatform.views import async_pdf_status

from .views import (
    access_log,
    assign_incident,
    create_workflow,
    delete_incident,
    download_incident_export,
    download_incident_pdf,
    download_incident_report_pdf,
    edit_incident,
    edit_workflow,
    export_incidents,
    get_form_list,
    get_incidents,
    incident_export_status,
    incident_pdf_download,
    review_workflow,
)

urlpatterns = [
    # Root
    path("", get_incidents, name="incidents"),
    # incidents reported by the regulator
    path("regulator_incidents", get_incidents, name="regulator_incidents"),
    # incident declaration
    path("declaration", get_form_list, name="declaration"),
    path("create_workflow", create_workflow, name="create_workflow"),
    path("edit_workflow", edit_workflow, name="edit_workflow"),
    path("review_workflow", review_workflow, name="review_workflow"),
    path(
        "incident/<uuid:incident_id>",
        edit_incident,
        name="regulator_incident_edit",
    ),
    path(
        "assign/<uuid:incident_id>",
        assign_incident,
        name="assign_incident",
    ),
    path(
        "access_log/<uuid:incident_id>",
        access_log,
        name="access_log",
    ),
    path(
        "download-pdf/<uuid:incident_id>",
        download_incident_pdf,
        name="download_incident_pdf",
    ),
    path(
        "download-incident-report-pdf/<uuid:incident_workflow_id>",
        download_incident_report_pdf,
        name="download_incident_report_pdf",
    ),
    path(
        "pdf/<uuid:task_id>/status",
        async_pdf_status,
        {"kind": "incident"},
        name="incident_pdf_status",
    ),
    path(
        "pdf/<uuid:task_id>/download",
        incident_pdf_download,
        name="incident_pdf_download",
    ),
    path(
        "delete/<uuid:incident_id>",
        delete_incident,
        name="delete_incident",
    ),
    path(
        "export_incidents",
        export_incidents,
        name="export_incidents",
    ),
    path(
        "export_incidents/<uuid:file_uuid>/status",
        incident_export_status,
        name="incident_export_status",
    ),
    path(
        "export_incidents/<uuid:file_uuid>/download",
        download_incident_export,
        name="download_incident_export",
    ),
]
