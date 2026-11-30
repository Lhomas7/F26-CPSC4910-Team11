"""Permanently delete an account, for administrators."""

from django.apps import apps
from django.db import models, transaction


@transaction.atomic
def delete_user_account(user):
    """Delete `user` and everything that belongs only to them.

    A driver's points, status, and purchase history is protected from
    accidental deletion, so it is removed here first, newest links first.
    Everything else either cascades with the user or keeps its audit row with
    the user cleared. Sponsor organizations are never deleted.
    """
    driver = getattr(user, 'driver_profile', None)
    if driver is not None:
        apps.get_model('catalog', 'RedemptionItem').objects.filter(
            redemption__driver=driver
        ).delete()
        apps.get_model('catalog', 'Redemption').objects.filter(driver=driver).delete()
        # Completed sales refuse deletes so reports aren't changed by accident.
        # Removing the account is the deliberate exception, so skip the guard.
        for sale in apps.get_model('reports', 'CompletedSale').objects.filter(driver=driver):
            models.Model.delete(sale)
        # all_objects includes undone adjustments, which still protect the driver.
        apps.get_model('drivers', 'PointTransaction').all_objects.filter(driver=driver).delete()
        apps.get_model('drivers', 'DriverStatusChange').objects.filter(driver=driver).delete()
    user.delete()
