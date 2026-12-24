from django.contrib import admin
from django.http import HttpRequest, HttpResponse
from django.urls import path


def healthz(_: HttpRequest) -> HttpResponse:
    return HttpResponse("ok", content_type="text/plain")


urlpatterns = [path("healthz", healthz), path("", admin.site.urls)]
