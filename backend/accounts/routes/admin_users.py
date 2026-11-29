from django.urls import path

from ..views.admin_password_reset import AdminSetPasswordView
from ..views.admin_users import (
    AdminAccountDetailView,
    AdminDriverDetailView,
    AdminDriverSponsorAssignView,
    AdminDriverSponsorRemoveView,
    AdminImpersonationStartView,
    AdminImpersonationStopView,
    AdminRegistrationSettingsView,
    AdminSponsorCompanyDetailView,
    AdminSponsorCompanyListView,
    AdminSponsorDetailView,
    AdminUserListView,
)

urlpatterns = [
    path(
        'admin/impersonation/<int:user_id>/',
        AdminImpersonationStartView.as_view(),
        name='admin-impersonation-start',
    ),
    path(
        'admin/impersonation/stop/',
        AdminImpersonationStopView.as_view(),
        name='admin-impersonation-stop',
    ),
    # The same stop for everyone who can view as someone, including sponsors.
    path('view-as/stop/', AdminImpersonationStopView.as_view(), name='view-as-stop'),
    path(
        'admin/sponsor-organizations/',
        AdminSponsorCompanyListView.as_view(),
        name='admin-sponsor-company-list',
    ),
    path(
        'admin/sponsor-organizations/<int:company_id>/',
        AdminSponsorCompanyDetailView.as_view(),
        name='admin-sponsor-company-detail',
    ),
    path(
        'admin/registration-settings/',
        AdminRegistrationSettingsView.as_view(),
        name='admin-registration-settings',
    ),
    path('admin/users/', AdminUserListView.as_view(), name='admin-user-list'),
    path(
        'admin/users/<int:user_id>/set-password/',
        AdminSetPasswordView.as_view(),
        name='admin-set-password',
    ),
    path(
        'admin/admins/<int:user_id>/',
        AdminAccountDetailView.as_view(),
        name='admin-account-detail',
    ),
    path(
        'admin/sponsors/<int:user_id>/',
        AdminSponsorDetailView.as_view(),
        name='admin-sponsor-detail',
    ),
    path(
        'admin/drivers/<int:user_id>/',
        AdminDriverDetailView.as_view(),
        name='admin-driver-detail',
    ),
    path(
        'admin/drivers/<int:user_id>/sponsors/',
        AdminDriverSponsorAssignView.as_view(),
        name='admin-driver-sponsor-assign',
    ),
    path(
        'admin/drivers/<int:user_id>/sponsors/<int:sponsor_id>/remove/',
        AdminDriverSponsorRemoveView.as_view(),
        name='admin-driver-sponsor-remove',
    ),
]
