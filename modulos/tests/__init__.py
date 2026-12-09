from django.conf import settings
from django.test import override_settings

# The core's apps, without the installation's modules: tests of the platform itself run against these (plus the
# example module where they need one), whatever MODULOS says.
APPS_DO_NUCLEO = [app for app in settings.INSTALLED_APPS if app not in settings.APPS_DOS_MODULOS]
SO_O_NUCLEO = override_settings(INSTALLED_APPS=APPS_DO_NUCLEO)
