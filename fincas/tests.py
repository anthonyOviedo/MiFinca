import base64
import json
import os
from decimal import Decimal
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import RequestDataTooBig
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils.datastructures import MultiValueDict
from django.utils import timezone
from PIL import Image

from fincas import aerial
from fincas.agronomy import build_agronomy_recommendation
from fincas.forms import (
    CropRecordForm,
    FarmForm,
    HarvestCounterForm,
    HarvestRegisterForm,
    HarvestReportForm,
    TaskForm,
    UserSettingsForm,
)
from fincas.models import AgronomyDocument, AgronomyRecommendation, CropImage, CropRecord, Farm, FarmAerialMap, HarvestReport, Organization, Role, Task
from fincas.templatetags.fincas_user import user_avatar_url
from fincas import views as fincas_views
from mifinca.oidc_backend import MiFincaOIDCBackend

TEST_STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}


class AerialPipelineTests(SimpleTestCase):
    @override_settings(AERIAL_STITCH_TIMEOUT_SECONDS=1)
    @patch("fincas.aerial._run_stitch_worker")
    def test_stitch_frames_uses_single_frame_fallback_on_timeout(self, mock_worker):
        mock_worker.side_effect = TimeoutError("worker took too long")

        with TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            frames = []
            for index, size in enumerate((32, 64), start=1):
                frame_path = root / f"frame_{index:04d}.jpg"
                Image.new("RGB", (size, size), color=(20 * index, 120, 80)).save(
                    frame_path
                )
                frames.append(frame_path)

            out_image = root / "mosaic.jpg"
            info = aerial.stitch_frames(frames, out_image)
            self.assertTrue(out_image.exists())

        self.assertEqual(info["mode"], "single_frame_timeout")
        self.assertEqual(info["frame_count"], 2)
        mock_worker.assert_called_once()


@override_settings(SECURE_SSL_REDIRECT=False, STORAGES=TEST_STORAGES)
class LoginViewTests(TestCase):
    def test_login_page_is_available_by_default(self):
        response = self.client.get(reverse("login"), {"next": "/plantas/"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Entrar con admin local")
        self.assertContains(
            response,
            f'{reverse("oidc_authentication_init")}?next=%2Fplantas%2F',
            html=False,
        )

    def test_login_can_still_redirect_directly_to_sso_when_requested(self):
        response = self.client.get(reverse("login"), {"sso": "1", "next": "/plantas/"})
        self.assertRedirects(
            response,
            f"{reverse('oidc_authentication_init')}?next=%2Fplantas%2F",
            fetch_redirect_response=False,
        )

    def test_regular_users_cannot_use_local_login(self):
        user = User.objects.create_user(
            username="jose",
            password="clave-segura-123",
            email="jose@example.com",
        )
        user.profile.role = Role.PEON
        user.profile.save(update_fields=["role"])

        response = self.client.post(
            reverse("login"),
            {
                "username": "jose",
                "password": "clave-segura-123",
                "next": "/",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "solo esta habilitado para el admin de emergencia")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_break_glass_admin_can_use_local_login(self):
        user = User.objects.create_superuser(
            username="adminlocal",
            password="clave-segura-123",
            email="admin@example.com",
        )
        user.profile.role = Role.SUPER_ADMIN
        user.profile.save(update_fields=["role"])

        response = self.client.post(
            reverse("login"),
            {
                "username": "adminlocal",
                "password": "clave-segura-123",
                "next": "/organizaciones/",
            },
        )

        self.assertRedirects(response, "/organizaciones/", fetch_redirect_response=False)


@override_settings(SECURE_SSL_REDIRECT=False, STORAGES=TEST_STORAGES)
class UserSettingsFormTests(TestCase):
    def test_oidc_users_cannot_change_local_password(self):
        user = User.objects.create_user(
            username="sofia",
            password="clave-segura-123",
            email="sofia@example.com",
        )
        user.profile.oidc_sub = "authentik-user-1"
        user.profile.save(update_fields=["oidc_sub"])

        form = UserSettingsForm(
            data={
                "email": "sofia@example.com",
                "current_password": "clave-segura-123",
                "password1": "NuevaClaveSegura123!",
                "password2": "NuevaClaveSegura123!",
            },
            user=user,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("SSO", form.non_field_errors()[0])


@override_settings(SECURE_SSL_REDIRECT=False, STORAGES=TEST_STORAGES)
class UserSettingsViewTests(TestCase):
    def test_user_settings_page_contains_theme_controls_and_no_floating_toggle(self):
        user = User.objects.create_user(
            username="mario",
            password="clave-segura-123",
            email="mario@example.com",
        )
        self.client.force_login(user)

        response = self.client.get(reverse("user_settings"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tema de la app")
        self.assertContains(response, 'data-theme-option="claro"', html=False)
        self.assertContains(response, 'data-theme-option="oscuro"', html=False)
        self.assertNotContains(response, "theme-bubble", html=False)


@override_settings(SECURE_SSL_REDIRECT=False, STORAGES=TEST_STORAGES)
class OIDCBackendSyncTests(TestCase):
    def test_sync_updates_role_and_organizations_from_claims(self):
        user = User.objects.create_user(
            username="maria",
            password="clave-segura-123",
            email="maria@example.com",
        )
        old_org = Organization.objects.create(name="Org Vieja")
        user.profile.organizations.add(old_org)

        backend = MiFincaOIDCBackend()
        backend._sync_user(
            user,
            {
                "sub": "oidc-sub-123",
                "email": "maria@example.com",
                "groups": ["mifinca-admin"],
                "organizations": ["Org Norte", {"name": "Org Sur"}, "Org Norte"],
            },
            created=False,
        )

        user.refresh_from_db()
        user.profile.refresh_from_db()
        self.assertEqual(user.profile.oidc_sub, "oidc-sub-123")
        self.assertEqual(user.profile.role, Role.ADMIN)
        self.assertSetEqual(
            set(user.profile.organizations.values_list("name", flat=True)),
            {"Org Norte", "Org Sur"},
        )

    def test_missing_organizations_claim_keeps_existing_memberships(self):
        user = User.objects.create_user(
            username="carlos",
            password="clave-segura-123",
            email="carlos@example.com",
        )
        existing_org = Organization.objects.create(name="Org Actual")
        user.profile.organizations.add(existing_org)

        backend = MiFincaOIDCBackend()
        backend._sync_user(
            user,
            {
                "sub": "oidc-sub-456",
                "email": "carlos@example.com",
                "groups": ["mifinca-peon"],
            },
            created=False,
        )

        self.assertSetEqual(
            set(user.profile.organizations.values_list("name", flat=True)),
            {"Org Actual"},
        )


class UserTemplateFiltersTests(TestCase):
    def test_user_avatar_url_returns_profile_avatar_when_available(self):
        user = User.objects.create_user(
            username="ana",
            password="clave-segura-123",
            email="ana@example.com",
        )
        user.profile.avatar.name = "profiles/ana.jpg"
        user.profile.avatar.storage.exists = Mock(return_value=True)

        self.assertEqual(
            user_avatar_url(user),
            f"{settings.MEDIA_URL}profiles/ana.jpg",
        )

    def test_user_avatar_url_returns_empty_when_file_is_missing(self):
        user = User.objects.create_user(
            username="mar",
            password="clave-segura-123",
            email="mar@example.com",
        )
        user.profile.avatar.name = "profiles/mar.jpg"
        user.profile.avatar.storage.exists = Mock(return_value=False)

        self.assertEqual(user_avatar_url(user), "")

    def test_user_avatar_url_returns_empty_without_avatar(self):
        user = User.objects.create_user(
            username="luis",
            password="clave-segura-123",
            email="luis@example.com",
        )

        self.assertEqual(user_avatar_url(user), "")


class FarmFormTests(TestCase):
    def test_commit_false_persists_polygon_after_save_m2m(self):
        farm = Farm.objects.create(
            name="Lote Norte",
            location="Naranjo",
            latitude="10.000000",
            longitude="-84.000000",
            plant_count=10,
        )
        polygon = {
            "type": "Polygon",
            "coordinates": [[[-84.0, 10.0], [-84.01, 10.0], [-84.01, 10.01], [-84.0, 10.0]]],
        }
        form = FarmForm(
            data={
                "name": "Lote Norte",
                "location": "Naranjo centro",
                "latitude": "10.123456",
                "longitude": "-84.123456",
                "size": "1500",
                "elevation": "1200",
                "plant_count": "25",
                "description": "Actualizada",
                "pending_tasks": "2",
                "polygon_json": json.dumps(polygon),
            },
            instance=farm,
        )

        self.assertTrue(form.is_valid(), form.errors)

        edited_farm = form.save(commit=False)
        edited_farm.save()
        form.save_m2m()
        farm.refresh_from_db()

        self.assertEqual(farm.location, "Naranjo centro")
        self.assertEqual(farm.area_polygon, polygon)

    def test_commit_false_clears_polygon_when_hidden_field_is_empty(self):
        farm = Farm.objects.create(
            name="Lote Sur",
            location="San Ramon",
            latitude="10.000000",
            longitude="-84.000000",
            plant_count=5,
            area_polygon={
                "type": "Polygon",
                "coordinates": [[[-84.0, 10.0], [-84.01, 10.0], [-84.0, 10.0]]],
            },
        )
        form = FarmForm(
            data={
                "name": "Lote Sur",
                "location": "San Ramon",
                "latitude": "10.000000",
                "longitude": "-84.000000",
                "size": "",
                "elevation": "",
                "plant_count": "5",
                "description": "",
                "pending_tasks": "0",
                "polygon_json": "",
            },
            instance=farm,
        )

        self.assertTrue(form.is_valid(), form.errors)

        edited_farm = form.save(commit=False)
        edited_farm.save()
        form.save_m2m()
        farm.refresh_from_db()

        self.assertIsNone(farm.area_polygon)


class HtmlDateWidgetTests(TestCase):
    def test_crop_record_form_renders_iso_dates_for_editing(self):
        org = Organization.objects.create(name="Org Widget")
        farm = Farm.objects.create(name="Finca Widget", location="Naranjo", organization=org)
        user = User.objects.create_user(username="widgetadmin", password="clave-segura-123")
        record = CropRecord.objects.create(
            farm=farm,
            crop_name="Cafe",
            category=CropRecord.PlantCategory.PLANTA,
            planting_date="2026-03-22",
            quantity=12,
            location_detail="Lote principal",
            last_pruning_date="2026-03-10",
            last_fertilization_date="2026-03-11",
            created_by=user,
        )

        form = CropRecordForm(instance=record)

        self.assertIn('value="2026-03-22"', str(form["planting_date"]))
        self.assertIn('value="2026-03-10"', str(form["last_pruning_date"]))
        self.assertIn('value="2026-03-11"', str(form["last_fertilization_date"]))

    def test_task_form_renders_iso_dates_for_editing(self):
        org = Organization.objects.create(name="Org Tareas")
        farm = Farm.objects.create(name="Finca Tareas", location="Grecia", organization=org)
        task = Task.objects.create(
            title="Podar lote",
            farm=farm,
            due_date="2026-04-02",
            scheduled_date="2026-04-01",
        )

        form = TaskForm(instance=task)

        self.assertIn('value="2026-04-02"', str(form["due_date"]))
        self.assertIn('value="2026-04-01"', str(form["scheduled_date"]))


    def test_harvest_report_form_renders_iso_date_for_editing(self):
        org = Organization.objects.create(name="Org Cosecha")
        farm = Farm.objects.create(name="Finca Cosecha", location="San Ramon", organization=org)
        report = HarvestReport.objects.create(
            farm=farm,
            report_date="2026-04-05",
            quantity=10,
        )

        form = HarvestReportForm(instance=report)

        self.assertIn('value="2026-04-05"', str(form["report_date"]))

    def test_harvest_counter_form_accepts_quarter_cajuelas(self):
        org = Organization.objects.create(name="Org Cuartos")
        farm = Farm.objects.create(name="Finca Cuartos", location="Naranjo", organization=org)
        harvester = User.objects.create_user(username="cosechadora")
        harvester.profile.role = Role.COSECHADOR
        harvester.profile.save(update_fields=["role"])
        harvester.profile.organizations.add(org)

        form = HarvestCounterForm(
            data={
                "report_date": "2026-05-21",
                "farm": str(farm.id),
                "price_per_cajuela": "1500",
                f"qty_{harvester.id}": "1.25",
            },
            farm_queryset=Farm.objects.filter(pk=farm.pk),
            harvesters=[harvester],
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(list(form.harvester_quantities()), [(harvester.id, Decimal("1.25"))])

    def test_harvest_register_form_combines_whole_and_quarters(self):
        org = Organization.objects.create(name="Org Registro")
        farm = Farm.objects.create(name="Finca Registro", location="Atenas", organization=org)

        form = HarvestRegisterForm(
            data={
                "report_date": "2026-05-21",
                "farm": str(farm.id),
                "quantity": "12",
                "quarter_cajuelas": "0.75",
            },
            farm_queryset=Farm.objects.filter(pk=farm.pk),
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.total_quantity, Decimal("12.75"))


class CropRecordFormModeTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Org Modos")
        self.farm = Farm.objects.create(
            name="Finca Modos",
            location="Lote central",
            organization=org,
        )

    def _data(self, mode, **overrides):
        data = {
            "record_mode": mode,
            "planting_date": "2026-05-15",
            "farm": str(self.farm.id),
            "crop_name": "Cafe",
            "species_name": "",
            "variety_name": "",
            "category": CropRecord.PlantCategory.PLANTA,
            "phenological_stage": "",
            "shade_level": "",
            "health_status": CropRecord.HealthStatus.SIN_REGISTRO,
            "location_detail": "Punto exacto marcado en mapa",
            "latitude": "",
            "longitude": "",
            "size": "90.5",
            "quantity": "24",
            "soil_notes": "",
            "last_pruning_date": "",
            "last_fertilization_date": "",
        }
        data.update(overrides)
        return data

    def test_planta_unica_sets_single_plant_fields(self):
        form = CropRecordForm(data=self._data("planta_unica"))

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["category"], CropRecord.PlantCategory.PLANTA)
        self.assertEqual(form.cleaned_data["quantity"], 1)
        self.assertIsNone(form.cleaned_data["size"])

    def test_plantacion_sets_crop_category_and_keeps_area_quantity(self):
        form = CropRecordForm(data=self._data("plantacion"))

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["category"], CropRecord.PlantCategory.CULTIVO)
        self.assertEqual(form.cleaned_data["quantity"], 24)
        self.assertEqual(form.cleaned_data["size"], Decimal("90.5"))

    def test_arbol_individual_sets_single_tree_fields(self):
        form = CropRecordForm(data=self._data("arbol_individual"))

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["category"], CropRecord.PlantCategory.ARBOL)
        self.assertEqual(form.cleaned_data["quantity"], 1)
        self.assertIsNone(form.cleaned_data["size"])

    def test_images_accept_multiple_files(self):
        files = MultiValueDict(
            {
                "images": [
                    SimpleUploadedFile("planta-1.jpg", b"img-1", content_type="image/jpeg"),
                    SimpleUploadedFile("planta-2.jpg", b"img-2", content_type="image/jpeg"),
                ]
            }
        )

        form = CropRecordForm(data=self._data("camara"), files=files)

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(len(form.cleaned_data["images"]), 2)

    def test_create_uses_camera_image_backup_when_file_input_is_empty(self):
        admin = User.objects.create_user(
            username="plantadmin",
            password="clave-segura-123",
            email="plantadmin@example.com",
        )
        admin.profile.role = Role.ADMIN
        admin.profile.save(update_fields=["role"])
        admin.profile.organizations.add(self.farm.organization)
        self.client.force_login(admin)
        image_data = base64.b64encode(b"iphone-camera-image").decode("ascii")

        with TemporaryDirectory() as tmpdir, self.settings(MEDIA_ROOT=tmpdir):
            response = self.client.post(
                reverse("crop_record_create"),
                data={
                    **self._data("camara"),
                    "camera_image_data": f"data:image/jpeg;base64,{image_data}",
                    "camera_image_name": "foto-iphone.jpg",
                    "camera_image_type": "image/jpeg",
                },
            )

            self.assertEqual(response.status_code, 302)
            record = CropRecord.objects.get(crop_name="Cafe")
            image = CropImage.objects.get(record=record)
            self.assertTrue(image.image.name.endswith(".jpg"))

    @override_settings(SECURE_SSL_REDIRECT=False, STORAGES=TEST_STORAGES)
    def test_plant_detail_renders_map_photo_panel(self):
        self.farm.latitude = Decimal("10.095217")
        self.farm.longitude = Decimal("-84.321479")
        self.farm.save(update_fields=["latitude", "longitude"])
        admin = User.objects.create_user(
            username="detailadmin",
            password="clave-segura-123",
            email="detailadmin@example.com",
        )
        admin.profile.role = Role.ADMIN
        admin.profile.save(update_fields=["role"])
        admin.profile.organizations.add(self.farm.organization)
        record = CropRecord.objects.create(
            farm=self.farm,
            crop_name="Rosas",
            category=CropRecord.PlantCategory.PLANTA,
            planting_date=date(2026, 5, 15),
            location_detail="Punto exacto marcado en mapa",
            latitude=Decimal("10.095217"),
            longitude=Decimal("-84.321479"),
            quantity=1,
        )
        self.client.force_login(admin)

        response = self.client.get(reverse("plant_detail", args=[record.id]), {"modal": "1"})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-plant-media')
        self.assertContains(response, 'data-plant-media-control="photos"')


@override_settings(SECURE_SSL_REDIRECT=False, STORAGES=TEST_STORAGES)
class AgronomyPageTests(TestCase):
    def test_agronomy_page_shows_org_filter_for_multi_org_users(self):
        org_norte = Organization.objects.create(name="Org Norte")
        org_sur = Organization.objects.create(name="Org Sur")
        admin = User.objects.create_user(
            username="agronomo",
            password="clave-segura-123",
            email="agronomo@example.com",
        )
        admin.profile.role = Role.ADMIN
        admin.profile.save(update_fields=["role"])
        admin.profile.organizations.add(org_norte, org_sur)

        Farm.objects.create(name="Finca Alta", location="Naranjo", organization=org_norte)
        Farm.objects.create(name="Finca Baja", location="San Ramon", organization=org_sur)

        self.client.force_login(admin)
        response = self.client.get(reverse("agronomy_chat"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="agronomy-org-filter"', html=False)
        self.assertContains(response, "Org Norte")
        self.assertContains(response, "Org Sur")
        self.assertContains(response, f'data-org-id="{org_norte.id}"', html=False)
        self.assertContains(response, f'data-org-id="{org_sur.id}"', html=False)

    def test_agronomy_page_shows_rotating_libraries_and_upload_form(self):
        org = Organization.objects.create(name="Org Biblioteca")
        admin = User.objects.create_user(
            username="bibliotecario",
            password="clave-segura-123",
            email="bibliotecario@example.com",
        )
        admin.profile.role = Role.ADMIN
        admin.profile.save(update_fields=["role"])
        admin.profile.organizations.add(org)

        self.client.force_login(admin)
        response = self.client.get(reverse("agronomy_chat"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Biblioteca de cafe")
        self.assertContains(response, "Botanica general de la region")
        self.assertContains(response, "Arboles de la region America Central")
        self.assertContains(response, 'value="upload_library_document"', html=False)


@override_settings(SECURE_SSL_REDIRECT=False, STORAGES=TEST_STORAGES)
class AerialUploadTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = User.objects.create_user(
            username="aerialadmin",
            password="clave-segura-123",
            email="aerialadmin@example.com",
        )
        self.user.profile.role = Role.SUPER_ADMIN
        self.user.profile.save(update_fields=["role"])
        self.farm = Farm.objects.create(name="Finca Aerea", location="Naranjo")
        self.client.force_login(self.user)

    @patch("fincas.views.dispatch_aerial_processing")
    def test_aerial_upload_accepts_video_over_five_mb(self, mock_dispatch):
        uploaded_file = SimpleUploadedFile(
            "vuelo.mp4",
            b"0" * (6 * 1024 * 1024),
            content_type="video/mp4",
        )

        response = self.client.post(
            reverse("farm_aerial_upload", args=[self.farm.id]),
            {"video": uploaded_file},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["exists"])
        self.assertEqual(payload["status"], "processing")
        self.assertEqual(payload["progress"], 4)
        self.assertEqual(payload["stage"], "En cola en el servidor")
        self.assertIn("Video recibido", payload["log"][0]["message"])
        mock_dispatch.assert_called_once()

    def test_aerial_upload_returns_json_when_request_exceeds_parser_limit(self):
        class BrokenFiles:
            def get(self, _key):
                raise RequestDataTooBig("too big")

        request = self.factory.post(reverse("farm_aerial_upload", args=[self.farm.id]))
        request.user = self.user
        request._files = BrokenFiles()
        request._post = {}

        response = fincas_views.aerial_upload(request, self.farm.id)

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response["Content-Type"], "application/json")
        payload = json.loads(response.content.decode("utf-8"))
        self.assertIn("tamaño permitido", payload["error"])

    @override_settings(AERIAL_UPLOAD_MAX_BYTES=2 * 1024 * 1024)
    def test_aerial_upload_rejects_files_over_effective_upload_cap(self):
        uploaded_file = SimpleUploadedFile(
            "vuelo.mp4",
            b"0" * (3 * 1024 * 1024),
            content_type="video/mp4",
        )

        response = self.client.post(
            reverse("farm_aerial_upload", args=[self.farm.id]),
            {"video": uploaded_file},
        )

        self.assertEqual(response.status_code, 400)
        payload = response.json()
        self.assertIn("máximo es 2 MB", payload["error"])

    @override_settings(AERIAL_PROCESSING_STALE_SECONDS=60)
    def test_aerial_status_marks_stale_processing_as_failed(self):
        aerial = FarmAerialMap.objects.create(
            farm=self.farm,
            video=SimpleUploadedFile("vuelo.mp4", b"123", content_type="video/mp4"),
            status=FarmAerialMap.Status.PROCESSING,
            processing_progress=52,
            processing_stage="Construyendo mosaico",
            processing_log=[
                {
                    "at": timezone.now().isoformat(),
                    "message": "Uniendo frames para construir el mapa aéreo.",
                }
            ],
            created_by=self.user,
        )
        FarmAerialMap.objects.filter(pk=aerial.pk).update(
            updated_at=timezone.now() - timedelta(minutes=5)
        )

        response = self.client.get(reverse("farm_aerial_status", args=[self.farm.id]))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["exists"])
        self.assertEqual(payload["status"], "failed")
        self.assertIn("quedó incompleto", payload["error"])
        self.assertEqual(payload["stage"], "Procesamiento interrumpido")
        self.assertGreaterEqual(payload["progress"], 52)
        self.assertIn("tiempo de espera", payload["log"][-1]["message"])

        aerial.refresh_from_db()
        self.assertEqual(aerial.status, FarmAerialMap.Status.FAILED)

    @override_settings(
        AERIAL_UPLOAD_MAX_BYTES=100 * 1024 * 1024,
        AERIAL_VIDEO_MAX_BYTES=250 * 1024 * 1024,
        AERIAL_UPLOAD_CHUNK_BYTES=24 * 1024 * 1024,
    )
    def test_farm_edit_page_uses_effective_upload_cap_in_modal(self):
        response = self.client.get(reverse("farm_edit", args=[self.farm.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'data-max-bytes="262144000"', html=False)
        self.assertContains(response, 'data-chunk-bytes="25165824"', html=False)
        self.assertContains(response, "La subida se envía en partes")
        self.assertContains(response, 'id="aerial-log"', html=False)
        self.assertContains(response, 'id="aerial-help-open"', html=False)
        self.assertContains(response, 'id="aerial-help-modal"', html=False)
        self.assertContains(response, 'id="aerial-dji-panel"', html=False)
        self.assertContains(response, "Plan por fotos para Mini 4 Pro")
        self.assertContains(response, "Generar misión DJI próximamente")

    def test_aerial_status_exposes_processing_progress_and_log(self):
        aerial = FarmAerialMap.objects.create(
            farm=self.farm,
            video=SimpleUploadedFile("vuelo.mp4", b"123", content_type="video/mp4"),
            status=FarmAerialMap.Status.PROCESSING,
            processing_progress=74,
            processing_stage="Construyendo mosaico",
            processing_log=[
                {
                    "at": timezone.now().isoformat(),
                    "message": "Se extrajeron 18 frames útiles del video.",
                },
                {
                    "at": timezone.now().isoformat(),
                    "message": "Uniendo frames para construir el mapa aéreo.",
                },
            ],
            created_by=self.user,
        )

        response = self.client.get(reverse("farm_aerial_status", args=[self.farm.id]))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["id"], aerial.id)
        self.assertEqual(payload["progress"], 74)
        self.assertEqual(payload["stage"], "Construyendo mosaico")
        self.assertEqual(payload["log"][-1]["message"], "Uniendo frames para construir el mapa aéreo.")

    def test_aerial_status_uses_authenticated_image_url(self):
        aerial = FarmAerialMap.objects.create(
            farm=self.farm,
            video=SimpleUploadedFile("vuelo.mp4", b"123", content_type="video/mp4"),
            image="aerial_maps/mapa.jpg",
            status=FarmAerialMap.Status.READY,
            processing_progress=100,
            processing_stage="Mapa listo",
            created_by=self.user,
        )

        response = self.client.get(reverse("farm_aerial_status", args=[self.farm.id]))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(
            payload["image_url"].split("?")[0],
            reverse("farm_aerial_image", args=[self.farm.id, aerial.id]),
        )

    def test_aerial_status_exposes_saved_bounds_rotation_and_anchors(self):
        bounds = [[10.1, -84.2], [10.2, -84.1]]
        anchors = [[10.2, -84.2], [10.2, -84.1], [10.1, -84.2]]
        aerial = FarmAerialMap.objects.create(
            farm=self.farm,
            video=SimpleUploadedFile("vuelo.mp4", b"123", content_type="video/mp4"),
            status=FarmAerialMap.Status.READY,
            processing_progress=100,
            processing_stage="Mapa listo",
            bounds_json={"bounds": bounds, "rotation": 725, "anchors": anchors},
            created_by=self.user,
        )

        response = self.client.get(reverse("farm_aerial_status", args=[self.farm.id]))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["id"], aerial.id)
        self.assertEqual(payload["bounds"], bounds)
        self.assertEqual(payload["rotation"], 5)
        self.assertEqual(payload["anchors"], anchors)

    def test_aerial_status_supports_legacy_bounds_list(self):
        bounds = [[10.1, -84.2], [10.2, -84.1]]
        FarmAerialMap.objects.create(
            farm=self.farm,
            video=SimpleUploadedFile("vuelo.mp4", b"123", content_type="video/mp4"),
            status=FarmAerialMap.Status.READY,
            processing_progress=100,
            processing_stage="Mapa listo",
            bounds_json=bounds,
            created_by=self.user,
        )

        response = self.client.get(reverse("farm_aerial_status", args=[self.farm.id]))

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["bounds"], bounds)
        self.assertEqual(payload["rotation"], 0)
        self.assertIsNone(payload["anchors"])

    def test_farm_detail_uses_authenticated_aerial_image_url_and_anchors(self):
        self.farm.latitude = "10.000000"
        self.farm.longitude = "-84.000000"
        self.farm.save(update_fields=["latitude", "longitude"])
        anchors = [[10.2, -84.2], [10.2, -84.1], [10.1, -84.2]]
        aerial = FarmAerialMap.objects.create(
            farm=self.farm,
            video=SimpleUploadedFile("vuelo.mp4", b"123", content_type="video/mp4"),
            image="aerial_maps/mapa.jpg",
            status=FarmAerialMap.Status.READY,
            processing_progress=100,
            processing_stage="Mapa listo",
            bounds_json={
                "bounds": [[10.1, -84.2], [10.2, -84.1]],
                "rotation": 12,
                "anchors": anchors,
            },
            created_by=self.user,
        )

        response = self.client.get(reverse("farm_detail", args=[self.farm.id]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response,
            reverse("farm_aerial_image", args=[self.farm.id, aerial.id]),
            html=False,
        )
        self.assertContains(response, '"rotation": 12.0', html=False)
        self.assertContains(response, '"anchors": [[10.2, -84.2], [10.2, -84.1], [10.1, -84.2]]', html=False)
        self.assertNotContains(response, "/media/aerial_maps/mapa.jpg", html=False)

    def test_aerial_image_serves_ready_map_file(self):
        with TemporaryDirectory() as media_root, self.settings(MEDIA_ROOT=media_root):
            aerial = FarmAerialMap.objects.create(
                farm=self.farm,
                video=SimpleUploadedFile("vuelo.mp4", b"123", content_type="video/mp4"),
                image=SimpleUploadedFile(
                    "mapa.jpg",
                    b"image-bytes",
                    content_type="image/jpeg",
                ),
                status=FarmAerialMap.Status.READY,
                processing_progress=100,
                processing_stage="Mapa listo",
                created_by=self.user,
            )

            response = self.client.get(
                reverse("farm_aerial_image", args=[self.farm.id, aerial.id])
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertEqual(b"".join(response.streaming_content), b"image-bytes")

    def test_aerial_save_position_persists_bounds_rotation_and_anchors(self):
        aerial = FarmAerialMap.objects.create(
            farm=self.farm,
            video=SimpleUploadedFile("vuelo.mp4", b"123", content_type="video/mp4"),
            status=FarmAerialMap.Status.READY,
            processing_progress=100,
            processing_stage="Mapa listo",
            created_by=self.user,
        )
        bounds = [[10.1, -84.2], [10.2, -84.1]]
        anchors = [[10.2, -84.2], [10.2, -84.1], [10.1, -84.2]]

        response = self.client.post(
            reverse("farm_aerial_position", args=[self.farm.id]),
            data=json.dumps({"bounds": bounds, "rotation": -35, "anchors": anchors}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["bounds"], bounds)
        self.assertEqual(payload["rotation"], 325)
        self.assertEqual(payload["anchors"], anchors)

        aerial.refresh_from_db()
        self.assertEqual(aerial.bounds_json["bounds"], bounds)
        self.assertEqual(aerial.bounds_json["rotation"], 325)
        self.assertEqual(aerial.bounds_json["anchors"], anchors)

    @patch("fincas.views.dispatch_aerial_processing")
    @override_settings(AERIAL_UPLOAD_CHUNK_BYTES=4, AERIAL_VIDEO_MAX_BYTES=20)
    def test_aerial_chunk_upload_can_reassemble_and_dispatch(self, mock_dispatch):
        init_response = self.client.post(
            reverse("farm_aerial_upload_init", args=[self.farm.id]),
            data=json.dumps(
                {
                    "name": "vuelo.mp4",
                    "size": 8,
                    "content_type": "video/mp4",
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(init_response.status_code, 200)
        init_payload = init_response.json()
        upload_id = init_payload["upload_id"]
        self.assertEqual(init_payload["chunk_size"], 4)

        first_chunk = self.client.post(
            reverse("farm_aerial_upload_chunk", args=[self.farm.id]),
            {
                "upload_id": upload_id,
                "chunk_index": "0",
                "total_chunks": "2",
                "total_size": "8",
                "chunk": SimpleUploadedFile("chunk-0.part", b"abcd"),
            },
        )
        second_chunk = self.client.post(
            reverse("farm_aerial_upload_chunk", args=[self.farm.id]),
            {
                "upload_id": upload_id,
                "chunk_index": "1",
                "total_chunks": "2",
                "total_size": "8",
                "chunk": SimpleUploadedFile("chunk-1.part", b"efgh"),
            },
        )

        self.assertEqual(first_chunk.status_code, 200)
        self.assertEqual(second_chunk.status_code, 200)

        complete_response = self.client.post(
            reverse("farm_aerial_upload_complete", args=[self.farm.id]),
            data=json.dumps(
                {
                    "upload_id": upload_id,
                    "total_chunks": 2,
                    "total_size": 8,
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(complete_response.status_code, 200)
        payload = complete_response.json()
        self.assertTrue(payload["exists"])
        self.assertEqual(payload["status"], "processing")
        self.assertEqual(payload["progress"], 4)
        self.assertEqual(payload["stage"], "En cola en el servidor")
        mock_dispatch.assert_called_once()

        aerial = FarmAerialMap.objects.get(pk=payload["id"])
        with aerial.video.open("rb") as fh:
            self.assertEqual(fh.read(), b"abcdefgh")

    @override_settings(AERIAL_VIDEO_MAX_BYTES=2 * 1024 * 1024)
    def test_aerial_upload_init_rejects_files_over_total_cap(self):
        response = self.client.post(
            reverse("farm_aerial_upload_init", args=[self.farm.id]),
            data=json.dumps(
                {
                    "name": "vuelo.mp4",
                    "size": 3 * 1024 * 1024,
                    "content_type": "video/mp4",
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        payload = response.json()
        self.assertIn("máximo total es 2 MB", payload["error"])


@override_settings(SECURE_SSL_REDIRECT=False, STORAGES=TEST_STORAGES)
class AgronomyApiTests(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Org Cafe")
        self.admin = User.objects.create_user(
            username="agroadmin",
            password="clave-segura-123",
            email="agroadmin@example.com",
        )
        self.admin.profile.role = Role.ADMIN
        self.admin.profile.save(update_fields=["role"])
        self.admin.profile.organizations.add(self.org)

        self.viewer = User.objects.create_user(
            username="visor",
            password="clave-segura-123",
            email="visor@example.com",
        )
        self.viewer.profile.role = Role.COSECHADOR
        self.viewer.profile.save(update_fields=["role"])
        self.viewer.profile.organizations.add(self.org)

        self.farm = Farm.objects.create(
            name="Finca Loma",
            location="Naranjo",
            organization=self.org,
            elevation=1200,
            climate_temp_c=21,
            climate_humidity=84,
        )

    def test_recommend_api_returns_structured_recommendations(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("agronomy_recommend_api"),
            data=json.dumps(
                {
                    "farm_id": self.farm.id,
                    "prompt": "Que tareas recomiendas para esta semana en cafe?",
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertIn("recommendation", payload)
        self.assertGreaterEqual(
            len(payload["recommendation"]["recommendations"]),
            1,
        )

    def test_recommend_api_includes_missing_plant_data_in_prompt(self):
        record = CropRecord.objects.create(
            farm=self.farm,
            crop_name="Cafe",
            category=CropRecord.PlantCategory.PLANTA,
            planting_date=timezone.localdate(),
            quantity=0,
            location_detail="Lote norte",
            created_by=self.admin,
        )

        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("agronomy_recommend_api"),
            data=json.dumps(
                {
                    "farm_id": self.farm.id,
                    "crop_record_id": record.id,
                    "prompt": "Que hago con esta planta esta semana?",
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        prompt = response.json()["recommendation"]["prompt"]
        self.assertIn("Datos de la planta que no sabemos", prompt)
        self.assertIn("Especie", prompt)
        self.assertIn("no los inventes", prompt)

    def test_recommend_api_uses_selected_library_as_document_context(self):
        AgronomyDocument.objects.create(
            library_name="Biblioteca de cafe",
            crop="cafe",
            title="Cafe oficial",
            topic="plagas",
            source_name="Cenicafe",
            source_url="https://example.com/cafe",
            summary="Fuente para cafe.",
        )
        AgronomyDocument.objects.create(
            library_name="Botanica general de la region",
            crop="botanica",
            title="Botanica tropical",
            topic="plagas",
            source_name="Universidad Regional",
            source_url="https://example.com/botanica",
            summary="Fuente botanica.",
        )

        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("agronomy_recommend_api"),
            data=json.dumps(
                {
                    "farm_id": self.farm.id,
                    "prompt": "Que tareas recomiendas para esta semana?",
                    "library": "botanica-general-de-la-region",
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        first_recommendation = payload["recommendation"]["recommendations"][0]
        self.assertEqual(
            first_recommendation["source_documents"][0]["library_name"],
            "Botanica general de la region",
        )

    def test_recommend_api_does_not_auto_use_docs_when_empty_doc_list_selected(self):
        AgronomyDocument.objects.create(
            library_name="Biblioteca de cafe",
            crop="cafe",
            title="Cafe oficial",
            topic="plagas",
            source_name="Cenicafe",
            source_url="https://example.com/cafe",
            summary="Fuente para cafe.",
        )

        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("agronomy_recommend_api"),
            data=json.dumps(
                {
                    "farm_id": self.farm.id,
                    "prompt": "Que tareas recomiendas para esta semana?",
                    "library": "biblioteca-de-cafe",
                    "document_ids": [],
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        for item in payload["recommendation"]["recommendations"]:
            self.assertEqual(item["source_documents"], [])
        self.assertNotIn("cafe", payload["recommendation"]["answer_text"].lower())

    def test_non_coffee_crop_does_not_get_coffee_specific_tasks(self):
        CropRecord.objects.create(
            farm=self.farm,
            crop_name="Limon",
            category=CropRecord.PlantCategory.ARBOL,
            planting_date=timezone.localdate(),
            quantity=1,
            location_detail="Punto marcado",
            created_by=self.admin,
        )

        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("agronomy_recommend_api"),
            data=json.dumps(
                {
                    "farm_id": self.farm.id,
                    "prompt": "Que tareas puedo hacer en esta finca?",
                    "document_ids": [],
                }
            ),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        rendered = json.dumps(payload["recommendation"], ensure_ascii=False).lower()
        self.assertNotIn("cafe", rendered)
        self.assertNotIn("roya", rendered)
        self.assertNotIn("broca", rendered)

    def test_admin_can_upload_document_to_new_library_from_agronomy_page(self):
        self.client.force_login(self.admin)
        uploaded_file = SimpleUploadedFile(
            "manual-botanica.txt",
            b"contenido botanico de prueba",
            content_type="text/plain",
        )

        response = self.client.post(
            reverse("agronomy_chat"),
            data={
                "action": "upload_library_document",
                "library_name": "Biblioteca del cliente",
                "source_name": "Cliente",
                "topic": "botanica",
                "country": "Costa Rica",
                "summary": "Material del cliente.",
                "files": uploaded_file,
            },
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            AgronomyDocument.objects.filter(
                library_name="Biblioteca del cliente",
            ).exists()
        )
        self.assertContains(response, "1 archivo subido")

    def test_confirm_api_creates_tasks_for_task_managers(self):
        recommendation = AgronomyRecommendation.objects.create(
            farm=self.farm,
            created_by=self.admin,
            prompt="Crea tareas",
            answer_text="Respuesta",
            recommendation_data=[
                {
                    "title": "Inspeccionar drenajes",
                    "description": "Revision preventiva por lluvia.",
                    "reasoning": "Lluvia alta",
                    "scheduled_date": "2026-03-30",
                    "due_date": "2026-03-31",
                    "confidence": 0.9,
                }
            ],
        )

        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("agronomy_confirm_api", args=[recommendation.id]),
            data=json.dumps({"selected_indexes": [0]}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Task.objects.filter(farm=self.farm, title="Inspeccionar drenajes").count(), 1)

    def test_confirm_api_can_dismiss_recommendation_without_creating_tasks(self):
        recommendation = AgronomyRecommendation.objects.create(
            farm=self.farm,
            created_by=self.admin,
            prompt="Crea tareas",
            answer_text="Respuesta",
            recommendation_data=[
                {
                    "title": "Revisar fertilizacion",
                    "description": "Confirmar ultima aplicacion.",
                    "reasoning": "Dato incompleto",
                    "scheduled_date": "2026-03-30",
                    "due_date": "2026-03-31",
                    "confidence": 0.7,
                }
            ],
        )

        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("agronomy_confirm_api", args=[recommendation.id]),
            data=json.dumps({"action": "dismiss"}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        recommendation.refresh_from_db()
        self.assertEqual(
            recommendation.status,
            AgronomyRecommendation.RecommendationStatus.DISMISSED,
        )
        self.assertFalse(Task.objects.filter(farm=self.farm, title="Revisar fertilizacion").exists())

    def test_confirm_api_rejects_non_task_managers(self):
        recommendation = AgronomyRecommendation.objects.create(
            farm=self.farm,
            created_by=self.admin,
            prompt="Crea tareas",
            answer_text="Respuesta",
            recommendation_data=[
                {
                    "title": "Monitorear roya",
                    "description": "Revision sanitaria.",
                    "reasoning": "Humedad alta",
                    "scheduled_date": "2026-03-30",
                    "due_date": "2026-03-31",
                    "confidence": 0.82,
                }
            ],
        )

        self.client.force_login(self.viewer)
        response = self.client.post(
            reverse("agronomy_confirm_api", args=[recommendation.id]),
            data=json.dumps({"selected_indexes": [0]}),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Task.objects.filter(farm=self.farm, title="Monitorear roya").exists())


@override_settings(SECURE_SSL_REDIRECT=False, STORAGES=TEST_STORAGES)
class AgronomyHostAgentTests(TestCase):
    @patch("fincas.agronomy.call_host_agronomy_agent")
    @patch("fincas.agronomy.refresh_farm_forecasts")
    @patch("fincas.agronomy.get_relevant_documents")
    def test_build_recommendation_prefers_host_agent_answer(
        self,
        mock_get_documents,
        mock_refresh_forecasts,
        mock_call_host_agent,
    ):
        org = Organization.objects.create(name="Org Host Agent")
        user = User.objects.create_user(
            username="hostagent",
            password="clave-segura-123",
            email="hostagent@example.com",
        )
        farm = Farm.objects.create(
            name="Finca Host",
            location="Naranjo",
            organization=org,
            elevation=1200,
            climate_temp_c=21,
            climate_humidity=84,
        )
        CropRecord.objects.create(
            farm=farm,
            crop_name="Cafe",
            category=CropRecord.PlantCategory.PLANTA,
            planting_date="2026-03-22",
            quantity=12,
            location_detail="Lote principal",
            created_by=user,
        )

        mock_get_documents.return_value = []
        mock_refresh_forecasts.return_value = []
        mock_call_host_agent.return_value = {
            "ok": True,
            "answer_text": "Respuesta enriquecida por Claude agronomo.",
            "session_id": "org-session-1",
            "session_key": "org:1",
            "resumed": False,
            "model": "claude-sonnet-4-6",
        }

        with patch.dict(
            os.environ,
            {
                "AGRONOMY_AGENT_URL": "http://host.containers.internal:3000/internal/agronomy/chat",
                "AGRONOMY_AGENT_API_KEY": "secreto",
            },
            clear=False,
        ):
            recommendation = build_agronomy_recommendation(
                farm=farm,
                prompt="Que recomiendas esta semana?",
                user=user,
            )

        self.assertEqual(recommendation.answer_text, "Respuesta enriquecida por Claude agronomo.")
        self.assertTrue(recommendation.supporting_context["host_agent"]["ok"])
        self.assertEqual(recommendation.supporting_context["host_agent"]["session_id"], "org-session-1")
