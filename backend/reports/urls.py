from django.urls import path

from .views import (
    AdminAuditReportExportView,
    AdminAuditReportView,
    InvoiceExportView,
    InvoiceView,
    SalesReportExportView,
    SalesReportOptionsView,
    SalesReportView,
    SponsorAuditReportExportView,
    SponsorAuditReportView,
    SponsorPointReportExportView,
    SponsorPointReportOptionsView,
    SponsorPointReportView,
)

app_name = 'reports'

urlpatterns = [
    path('reports/sales/options/', SalesReportOptionsView.as_view(), name='sales-options'),
    path('reports/sales/export/', SalesReportExportView.as_view(), name='sales-export'),
    path('reports/sales/', SalesReportView.as_view(), name='sales'),
    path('reports/invoices/export/', InvoiceExportView.as_view(), name='invoice-export'),
    path('reports/invoices/', InvoiceView.as_view(), name='invoice'),
    path('reports/audit/export/', AdminAuditReportExportView.as_view(), name='audit-export'),
    path('reports/audit/', AdminAuditReportView.as_view(), name='audit'),
    path(
        'reports/sponsor/audit/export/',
        SponsorAuditReportExportView.as_view(),
        name='sponsor-audit-export',
    ),
    path('reports/sponsor/audit/', SponsorAuditReportView.as_view(), name='sponsor-audit'),
    path(
        'reports/sponsor/points/options/',
        SponsorPointReportOptionsView.as_view(),
        name='sponsor-points-options',
    ),
    path(
        'reports/sponsor/points/export/',
        SponsorPointReportExportView.as_view(),
        name='sponsor-points-export',
    ),
    path('reports/sponsor/points/', SponsorPointReportView.as_view(), name='sponsor-points'),
]
