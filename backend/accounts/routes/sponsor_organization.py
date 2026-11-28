from django.urls import path

from ..views.sponsor_organization import (
    SponsorOrganizationView,
    SponsorPointLimitsView,
    SponsorPricingView,
    SponsorTeamListView,
    SponsorTeamMemberView,
)

urlpatterns = [
    path('sponsor/organization/', SponsorOrganizationView.as_view(), name='sponsor-organization'),
    path(
        'sponsor/organization/pricing/',
        SponsorPricingView.as_view(),
        name='sponsor-organization-pricing',
    ),
    path(
        'sponsor/organization/point-limits/',
        SponsorPointLimitsView.as_view(),
        name='sponsor-organization-point-limits',
    ),
    path('sponsor/team/', SponsorTeamListView.as_view(), name='sponsor-team'),
    path(
        'sponsor/team/<int:user_id>/',
        SponsorTeamMemberView.as_view(),
        name='sponsor-team-member',
    ),
]
