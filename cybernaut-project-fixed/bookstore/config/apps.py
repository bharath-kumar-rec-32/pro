from django.contrib.admin.apps import AdminConfig
from django.contrib.auth.apps import AuthConfig
from django.contrib.contenttypes.apps import ContentTypesConfig

AUTO = "django_mongodb_backend.fields.ObjectIdAutoField"


class MongoAdminConfig(AdminConfig):
    default_auto_field = AUTO


class MongoAuthConfig(AuthConfig):
    default_auto_field = AUTO


class MongoContentTypesConfig(ContentTypesConfig):
    default_auto_field = AUTO
