from django.urls import path, register_converter
from . import views


class ObjectIdConverter:
    regex = "[0-9a-fA-F]{24}"

    def to_python(self, value):
        return value

    def to_url(self, value):
        return str(value)


register_converter(ObjectIdConverter, "objectid")

urlpatterns = [
    path("", views.home, name="home"),
    path("books/", views.book_list, name="books"),
    path("category/<slug:slug>/", views.book_list, name="category"),
    path("book/<objectid:pk>/", views.book_detail, name="detail"),
    path("book/<objectid:pk>/summary/", views.ai_summary, name="ai_summary"),
    path("cart/", views.cart, name="cart"),
    path("cart/add/<objectid:pk>/", views.add_to_cart, name="add_to_cart"),
    path("cart/update/<objectid:pk>/", views.cart_update, name="cart_update"),
    path("checkout/", views.checkout, name="checkout"),
    path("order/<objectid:pk>/done/", views.success, name="success"),
    path("subscribe/", views.subscribe, name="subscribe"),
]
