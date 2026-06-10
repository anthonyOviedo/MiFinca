import json
from decimal import Decimal
from pathlib import Path

from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.utils import timezone

from .models import (
    AgronomyDocument,
    CropPoint,
    CropRecord,
    DEFAULT_AGRONOMY_LIBRARY_NAME,
    Farm,
    HarvestReceiverInvoice,
    HarvestReport,
    Organization,
    Role,
    Task,
    TaskStatus,
)


class MultiFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultiFileField(forms.FileField):
    widget = MultiFileInput

    def clean(self, data, initial=None):
        single_clean = super().clean
        if not data:
            return []
        if not isinstance(data, (list, tuple)):
            data = [data]
        return [single_clean(item, initial) for item in data]


def _html5_date_input() -> forms.DateInput:
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


def _set_today_initial(form: forms.BaseForm, *field_names: str) -> None:
    if form.is_bound:
        return
    today = timezone.localdate()
    for field_name in field_names:
        if field_name not in form.fields:
            continue
        if form.initial.get(field_name) not in (None, ""):
            continue
        field = form.fields[field_name]
        if callable(field.initial) or field.initial not in (None, ""):
            continue
        instance = getattr(form, "instance", None)
        if instance is not None and getattr(instance, field_name, None) not in (None, ""):
            continue
        field.initial = today


class TaskStepNameForm(forms.Form):
    title = forms.CharField(label="Nombre", max_length=140)


class TaskStepFarmForm(forms.Form):
    farm = forms.ModelChoiceField(queryset=Farm.objects.order_by("name"), label="Finca")


class TaskStepDueForm(forms.Form):
    due_date = forms.DateField(
        label="Dia limite",
        initial=timezone.localdate,
        widget=_html5_date_input(),
    )


class TaskQuickCreateForm(forms.Form):
    title = forms.CharField(label="Nombre", max_length=140)
    farm = forms.ModelChoiceField(queryset=Farm.objects.order_by("name"), label="Finca")
    due_date = forms.DateField(
        label="Dia limite",
        widget=_html5_date_input(),
    )

    def __init__(self, *args, **kwargs):
        farm_queryset = kwargs.pop("farm_queryset", None)
        super().__init__(*args, **kwargs)
        if farm_queryset is not None:
            self.fields["farm"].queryset = farm_queryset
        _set_today_initial(self, "due_date")


class AgronomyChatForm(forms.Form):
    farm = forms.ModelChoiceField(queryset=Farm.objects.order_by("name"), label="Finca")
    prompt = forms.CharField(
        label="Pregunta",
        widget=forms.Textarea(
            attrs={
                "rows": 4,
                "placeholder": (
                    "Ejemplo: Que tareas recomiendas esta semana para esta finca "
                    "segun clima, altura y registros disponibles?"
                ),
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        farm_queryset = kwargs.pop("farm_queryset", None)
        super().__init__(*args, **kwargs)
        if farm_queryset is not None:
            self.fields["farm"].queryset = farm_queryset


class AgronomyDocumentUploadForm(forms.Form):
    library_name = forms.CharField(label="Biblioteca", max_length=120)
    source_name = forms.CharField(label="Fuente", max_length=120, required=False)
    topic = forms.CharField(label="Tema", max_length=80, required=False)
    country = forms.CharField(label="Region o pais", max_length=80, required=False)
    summary = forms.CharField(
        label="Resumen",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Describe brevemente el material subido."}),
    )
    files = MultiFileField(
        label="Archivos",
        widget=MultiFileInput(
            attrs={
                "multiple": True,
                "accept": ".pdf,.doc,.docx,.txt,.md,.csv,application/pdf,text/plain",
            }
        ),
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["library_name"].widget.attrs["list"] = "agronomy-library-options"
        if not self.is_bound:
            self.fields["library_name"].initial = DEFAULT_AGRONOMY_LIBRARY_NAME
            self.fields["source_name"].initial = "Cliente"
        self._uploaded_files = []

    def clean_library_name(self):
        library_name = (self.cleaned_data.get("library_name") or "").strip()
        if not library_name:
            raise forms.ValidationError("Escribe el nombre de la biblioteca.")
        return library_name

    def clean_source_name(self):
        source_name = (self.cleaned_data.get("source_name") or "").strip()
        return source_name or "Cliente"

    def clean(self):
        cleaned = super().clean()
        uploaded_files = [
            file
            for file in self.files.getlist("files")
            if file and getattr(file, "size", 0) > 0
        ]
        if not uploaded_files:
            self.add_error("files", "Selecciona al menos un archivo para subir.")
        self._uploaded_files = uploaded_files
        return cleaned

    def _infer_crop(self, library_name: str) -> str:
        normalized = library_name.strip().lower()
        if normalized == DEFAULT_AGRONOMY_LIBRARY_NAME.lower():
            return "cafe"
        if "botanica" in normalized:
            return "botanica"
        if "arbol" in normalized:
            return "arboles"
        return "general"

    def save(self, *, user) -> list[AgronomyDocument]:
        library_name = self.cleaned_data["library_name"]
        source_name = self.cleaned_data["source_name"]
        topic = (self.cleaned_data.get("topic") or "").strip()
        country = (self.cleaned_data.get("country") or "").strip()
        summary = (self.cleaned_data.get("summary") or "").strip()
        crop_name = self._infer_crop(library_name)
        documents: list[AgronomyDocument] = []
        for uploaded_file in self._uploaded_files:
            filename = Path(uploaded_file.name).stem.replace("_", " ").replace("-", " ").strip()
            title = filename.title() or "Documento agronomico"
            documents.append(
                AgronomyDocument.objects.create(
                    library_name=library_name,
                    crop=crop_name,
                    title=title,
                    topic=topic,
                    source_name=source_name,
                    country=country,
                    content_type=getattr(uploaded_file, "content_type", "") or "",
                    file=uploaded_file,
                    uploaded_by=user,
                    summary=summary,
                )
            )
        return documents


class UserCreateForm(forms.Form):
    username = forms.CharField(label="Usuario", max_length=150)
    email = forms.EmailField(label="Correo", required=False)
    whatsapp = forms.CharField(label="WhatsApp", max_length=30, required=False)
    avatar = forms.ImageField(label="Foto de perfil", required=False, widget=forms.FileInput)
    role = forms.ChoiceField(label="Rol", choices=Role.choices)
    organizations = forms.ModelMultipleChoiceField(
        queryset=Organization.objects.order_by("name"),
        label="Organizaciones",
        required=False,
    )
    password1 = forms.CharField(label="Clave", widget=forms.PasswordInput)
    password2 = forms.CharField(label="Repetir clave", widget=forms.PasswordInput)

    def __init__(self, *args, **kwargs):
        role_choices = kwargs.pop("role_choices", None)
        organization_queryset = kwargs.pop("organization_queryset", None)
        show_organizations = kwargs.pop("show_organizations", False)
        super().__init__(*args, **kwargs)
        self.fields["avatar"].widget.attrs["accept"] = "image/*"
        if role_choices is not None:
            self.fields["role"].choices = role_choices
        if not show_organizations:
            self.fields.pop("organizations", None)
        elif organization_queryset is not None:
            self.fields["organizations"].queryset = organization_queryset

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError("Usuario ya existe.")
        return username

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("password1") != cleaned.get("password2"):
            raise forms.ValidationError("Las claves no coinciden.")
        return cleaned

    def save(self):
        user = User(
            username=self.cleaned_data["username"],
            email=self.cleaned_data.get("email", ""),
        )
        user.set_password(self.cleaned_data["password1"])
        role = self.cleaned_data["role"]
        if role in (Role.ADMIN, Role.SUPER_ADMIN):
            user.is_staff = True
        user.save()
        profile = getattr(user, "profile", None)
        if profile:
            profile.role = role
            profile.whatsapp = self.cleaned_data.get("whatsapp", "")
            avatar = self.cleaned_data.get("avatar")
            if avatar:
                profile.avatar = avatar
            profile.save(update_fields=["role", "whatsapp", "avatar"])
        return user


class UserSettingsForm(forms.Form):
    email = forms.EmailField(label="Correo", required=False)
    whatsapp = forms.CharField(
        label="WhatsApp", max_length=30, required=False,
        widget=forms.TextInput(attrs={"autocomplete": "tel"}),
    )
    avatar = forms.ImageField(label="Foto de perfil", required=False, widget=forms.FileInput)
    avatar_clear = forms.BooleanField(label="Quitar foto actual", required=False)
    current_password = forms.CharField(
        label="Clave actual",
        required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )
    password1 = forms.CharField(
        label="Nueva clave",
        required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="Repetir nueva clave",
        required=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user")
        super().__init__(*args, **kwargs)
        self.password_changed = False
        self.fields["email"].initial = self.user.email
        self.fields["avatar"].widget.attrs["accept"] = "image/*"
        profile = getattr(self.user, "profile", None)
        self.supports_local_password = not bool(profile and profile.oidc_sub)
        if profile:
            self.fields["whatsapp"].initial = profile.whatsapp

    def clean(self):
        cleaned = super().clean()
        current_password = cleaned.get("current_password") or ""
        password1 = cleaned.get("password1") or ""
        password2 = cleaned.get("password2") or ""
        wants_password_change = bool(current_password or password1 or password2)
        if not wants_password_change:
            return cleaned
        if not self.supports_local_password:
            raise forms.ValidationError(
                "Tu acceso se administra por SSO. Cambia la clave desde Authentik."
            )
        if not current_password:
            self.add_error("current_password", "Debes escribir tu clave actual.")
        elif not self.user.check_password(current_password):
            self.add_error("current_password", "La clave actual es incorrecta.")
        if not password1:
            self.add_error("password1", "Debes escribir una nueva clave.")
        if not password2:
            self.add_error("password2", "Debes repetir la nueva clave.")
        if password1 and password2 and password1 != password2:
            self.add_error("password2", "Las claves no coinciden.")
        if password1 and not self.errors.get("password1") and not self.errors.get("password2"):
            try:
                validate_password(password1, self.user)
            except forms.ValidationError as exc:
                self.add_error("password1", exc)
        return cleaned

    def save(self):
        self.user.email = self.cleaned_data.get("email", "")
        password1 = self.cleaned_data.get("password1") or ""
        if password1:
            self.user.set_password(password1)
            self.password_changed = True
            self.user.save(update_fields=["email", "password"])
        else:
            self.user.save(update_fields=["email"])
        profile = getattr(self.user, "profile", None)
        if profile:
            profile.whatsapp = self.cleaned_data.get("whatsapp", "")
            if self.cleaned_data.get("avatar_clear"):
                profile.avatar = None
            avatar = self.cleaned_data.get("avatar")
            if avatar and not self.cleaned_data.get("avatar_clear"):
                profile.avatar = avatar
            profile.save(update_fields=["whatsapp", "avatar"])
        return self.user


class UserEditForm(forms.Form):
    username = forms.CharField(label="Usuario", max_length=150)
    email = forms.EmailField(label="Correo", required=False)
    whatsapp = forms.CharField(
        label="WhatsApp", max_length=30, required=False,
        widget=forms.TextInput(attrs={"autocomplete": "tel"}),
    )
    avatar = forms.ImageField(label="Foto de perfil", required=False, widget=forms.FileInput)
    avatar_clear = forms.BooleanField(label="Quitar foto actual", required=False)
    role = forms.ChoiceField(label="Rol", choices=Role.choices)
    organizations = forms.ModelMultipleChoiceField(
        queryset=Organization.objects.order_by("name"),
        label="Organizaciones",
        required=False,
    )
    password1 = forms.CharField(
        label="Nueva clave",
        required=False,
        widget=forms.PasswordInput,
    )
    password2 = forms.CharField(
        label="Repetir clave",
        required=False,
        widget=forms.PasswordInput,
    )

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user")
        role_choices = kwargs.pop("role_choices", None)
        organization_queryset = kwargs.pop("organization_queryset", None)
        show_organizations = kwargs.pop("show_organizations", False)
        super().__init__(*args, **kwargs)
        self.fields["username"].initial = self.user.username
        self.fields["email"].initial = self.user.email
        self.fields["avatar"].widget.attrs["accept"] = "image/*"
        role = getattr(self.user.profile, "role", Role.PEON)
        self.fields["role"].initial = role
        if role_choices is not None:
            self.fields["role"].choices = role_choices
        if not show_organizations:
            self.fields.pop("organizations", None)
        else:
            if organization_queryset is not None:
                self.fields["organizations"].queryset = organization_queryset
            if hasattr(self.user, "profile"):
                self.fields["organizations"].initial = self.user.profile.organizations.all()
                self.fields["whatsapp"].initial = self.user.profile.whatsapp

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        qs = User.objects.filter(username=username).exclude(pk=self.user.pk)
        if qs.exists():
            raise forms.ValidationError("Usuario ya existe.")
        return username

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")
        if password1 or password2:
            if password1 != password2:
                raise forms.ValidationError("Las claves no coinciden.")
        return cleaned

    def save(self):
        self.user.username = self.cleaned_data["username"]
        self.user.email = self.cleaned_data.get("email", "")
        role = self.cleaned_data["role"]
        if role in (Role.ADMIN, Role.SUPER_ADMIN) or self.user.is_superuser:
            self.user.is_staff = True
        else:
            self.user.is_staff = False
        password1 = self.cleaned_data.get("password1")
        if password1:
            self.user.set_password(password1)
        self.user.save()
        profile = getattr(self.user, "profile", None)
        if profile:
            profile.role = role
            profile.whatsapp = self.cleaned_data.get("whatsapp", "")
            if self.cleaned_data.get("avatar_clear"):
                profile.avatar = None
            else:
                avatar = self.cleaned_data.get("avatar")
                if avatar:
                    profile.avatar = avatar
            profile.save(update_fields=["role", "whatsapp", "avatar"])
        return self.user


class FarmForm(forms.ModelForm):
    polygon_json = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        show_organization = kwargs.pop("show_organization", False)
        organization_queryset = kwargs.pop("organization_queryset", None)
        harvester_queryset = kwargs.pop("harvester_queryset", None)
        super().__init__(*args, **kwargs)
        if not show_organization:
            self.fields.pop("organization", None)
        elif organization_queryset is not None:
            self.fields["organization"].queryset = organization_queryset
        if harvester_queryset is None:
            harvester_queryset = User.objects.filter(
                profile__role__in=[Role.COSECHADOR, Role.PEON, Role.PEON_ADMIN]
            ).order_by("first_name", "username")
        self.fields["harvesters"].queryset = harvester_queryset
        self.fields["harvesters"].required = False
        if self.instance and self.instance.pk:
            if self.instance.area_polygon:
                self.fields["polygon_json"].initial = json.dumps(self.instance.area_polygon)

    class Meta:
        model = Farm
        fields = [
            "name",
            "location",
            "organization",
            "latitude",
            "longitude",
            "size",
            "elevation",
            "plant_count",
            "description",
            "harvesters",
        ]
        labels = {
            "name": "Nombre",
            "location": "Ubicacion",
            "organization": "Organizacion",
            "latitude": "Latitud",
            "longitude": "Longitud",
            "size": "Tamano (m2)",
            "elevation": "Altura",
            "plant_count": "Cant matas",
            "description": "Descripcion",
            "harvesters": "Cosechadores asignados",
        }
        widgets = {
            "latitude": forms.NumberInput(attrs={"step": "any"}),
            "longitude": forms.NumberInput(attrs={"step": "any"}),
            "size": forms.NumberInput(attrs={"step": "any"}),
            "harvesters": forms.CheckboxSelectMultiple,
        }
        help_texts = {
            "latitude": "Usa ubicacion real para calcular altura y clima.",
            "longitude": "Se completa junto a la latitud.",
            "size": "Se puede calcular dibujando un poligono en el mapa (m2).",
            "elevation": "Se actualiza al guardar si hay latitud/longitud.",
        }

    def save(self, commit=True):
        farm = super().save(commit=commit)
        polygon_raw = self.cleaned_data.get("polygon_json", "")
        if commit:
            self._save_polygon(farm, polygon_raw)
        else:
            original_save_m2m = getattr(self, "save_m2m", None)

            def save_m2m_with_polygon():
                if callable(original_save_m2m):
                    original_save_m2m()
                self._save_polygon(self.instance, polygon_raw)

            self.save_m2m = save_m2m_with_polygon
        return farm

    def _save_polygon(self, farm: Farm, polygon_raw: str) -> None:
        if not polygon_raw:
            farm.area_polygon = None
            farm.save(update_fields=["area_polygon"])
            return
        try:
            data = json.loads(polygon_raw)
        except json.JSONDecodeError:
            data = None
        farm.area_polygon = data
        farm.save(update_fields=["area_polygon"])


class TaskForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        allow_status = kwargs.pop("allow_status", True)
        farm_queryset = kwargs.pop("farm_queryset", None)
        assignee_queryset = kwargs.pop("assignee_queryset", None)
        super().__init__(*args, **kwargs)
        if assignee_queryset is not None:
            self.fields["assigned_to"].queryset = assignee_queryset
        else:
            self.fields["assigned_to"].queryset = User.objects.order_by("username")
        if farm_queryset is not None:
            self.fields["farm"].queryset = farm_queryset
        if not allow_status:
            self.fields.pop("status")
        _set_today_initial(self, "due_date", "scheduled_date")

    class Meta:
        model = Task
        fields = [
            "title",
            "description",
            "status",
            "due_date",
            "scheduled_date",
            "assigned_to",
            "farm",
        ]
        widgets = {
            "due_date": _html5_date_input(),
            "scheduled_date": _html5_date_input(),
        }
        labels = {
            "title": "Titulo",
            "description": "Descripcion",
            "status": "Estado",
            "due_date": "Fecha limite",
            "scheduled_date": "Dia de realizacion",
            "assigned_to": "Por quien",
            "farm": "Finca",
        }


class TaskStatusForm(forms.ModelForm):
    class Meta:
        model = TaskStatus
        fields = ["name", "order", "color"]
        labels = {
            "name": "Nombre",
            "order": "Orden",
            "color": "Color",
        }


class OrganizationForm(forms.ModelForm):
    class Meta:
        model = Organization
        fields = ["name"]
        labels = {"name": "Nombre"}

    def validate_unique(self):
        # La unicidad se garantiza con auto-sufijo en Organization.save()
        # (CASA -> CASA 2), en vez de rechazar el nombre duplicado.
        pass


class HarvestReportForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["farm"].queryset = Farm.objects.order_by("name")
        _set_today_initial(self, "report_date")

    class Meta:
        model = HarvestReport
        fields = ["report_date", "farm", "quantity", "price_per_cajuela", "notes"]
        labels = {
            "report_date": "Dia",
            "farm": "Finca",
            "quantity": "Cajuelas",
            "price_per_cajuela": "Pago por cajuela",
            "notes": "Notas",
        }
        widgets = {
            "report_date": _html5_date_input(),
            "quantity": forms.NumberInput(attrs={"min": "0", "step": "0.25", "inputmode": "decimal"}),
            "price_per_cajuela": forms.NumberInput(attrs={"min": "0", "step": "0.01", "inputmode": "decimal"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }


class HarvestReceiverInvoiceForm(forms.ModelForm):
    class Meta:
        model = HarvestReceiverInvoice
        fields = ["receiver_name", "quantity_received", "invoice_file", "notes"]
        labels = {
            "receiver_name": "Recibidor",
            "quantity_received": "Cajuelas en la factura",
            "invoice_file": "Foto o PDF de la factura",
            "notes": "Notas",
        }
        widgets = {
            "receiver_name": forms.TextInput(
                attrs={"placeholder": "Nombre del recibidor o beneficio"}
            ),
            "quantity_received": forms.NumberInput(
                attrs={"min": "0", "step": "0.25", "inputmode": "decimal"}
            ),
            "invoice_file": forms.ClearableFileInput(
                attrs={"accept": "image/*,.pdf"}
            ),
            "notes": forms.Textarea(
                attrs={"rows": 2, "placeholder": "Diferencias, observaciones..."}
            ),
        }


class HarvestStepDateForm(forms.Form):
    report_date = forms.DateField(
        label="Dia",
        initial=timezone.localdate,
        widget=_html5_date_input(),
    )


class HarvestStepFarmForm(forms.Form):
    farm = forms.ModelChoiceField(queryset=Farm.objects.order_by("name"), label="Finca")

    def __init__(self, *args, **kwargs):
        farm_queryset = kwargs.pop("farm_queryset", None)
        super().__init__(*args, **kwargs)
        if farm_queryset is not None:
            self.fields["farm"].queryset = farm_queryset


class HarvestStepQuantityForm(forms.Form):
    quantity = forms.DecimalField(
        label="Cajuelas",
        initial=0,
        min_value=0,
        max_value=2000,
        decimal_places=2,
        max_digits=8,
        widget=forms.NumberInput(
            attrs={
                "type": "number",
                "min": "0",
                "max": "2000",
                "step": "0.25",
                "inputmode": "decimal",
                "class": "quantity-number",
            }
        ),
    )
    price_per_cajuela = forms.DecimalField(
        label="Pago por cajuela",
        initial=0,
        min_value=0,
        max_value=999999,
        decimal_places=2,
        max_digits=10,
        widget=forms.NumberInput(
            attrs={
                "type": "number",
                "min": "0",
                "max": "999999",
                "step": "0.01",
                "inputmode": "decimal",
                "class": "quantity-number",
            }
        ),
    )


class HarvestRegisterForm(forms.Form):
    report_date = forms.DateField(
        label="Dia",
        initial=timezone.localdate,
        widget=_html5_date_input(),
    )
    farm = forms.ModelChoiceField(queryset=Farm.objects.order_by("name"), label="Finca")
    quantity = forms.IntegerField(
        label="Cajuelas completas",
        initial=0,
        min_value=0,
        max_value=2000,
        widget=forms.NumberInput(
            attrs={
                "type": "number",
                "min": "0",
                "max": "2000",
                "step": "1",
                "inputmode": "numeric",
                "class": "register-quantity-input",
                "data-register-whole": "1",
            }
        ),
    )
    quarter_cajuelas = forms.DecimalField(
        required=False,
        initial=Decimal("0"),
        min_value=0,
        max_value=Decimal("0.75"),
        decimal_places=2,
        max_digits=3,
        widget=forms.HiddenInput(attrs={"data-register-quarters": "1"}),
    )
    harvester = forms.ModelChoiceField(
        queryset=User.objects.none(),
        required=False,
        label="Cosechador",
        widget=forms.HiddenInput(attrs={"data-register-harvester": "1"}),
    )

    def __init__(self, *args, **kwargs):
        farm_queryset = kwargs.pop("farm_queryset", None)
        harvester_queryset = kwargs.pop("harvester_queryset", None)
        super().__init__(*args, **kwargs)
        if farm_queryset is not None:
            self.fields["farm"].queryset = farm_queryset
        if harvester_queryset is not None:
            self.fields["harvester"].queryset = harvester_queryset
        _set_today_initial(self, "report_date")

    def clean_quarter_cajuelas(self):
        value = self.cleaned_data.get("quarter_cajuelas") or Decimal("0")
        allowed_values = {Decimal("0"), Decimal("0.25"), Decimal("0.50"), Decimal("0.75")}
        if value not in allowed_values:
            raise forms.ValidationError("Selecciona cuartos validos de cajuela.")
        return value

    @property
    def total_quantity(self) -> Decimal:
        if not hasattr(self, "cleaned_data"):
            return Decimal("0")
        whole = self.cleaned_data.get("quantity") or 0
        quarters = self.cleaned_data.get("quarter_cajuelas") or Decimal("0")
        return Decimal(whole) + quarters


class HarvestCounterForm(forms.Form):
    """Single-page counter: date + farm header, then one qty field per harvester."""

    report_date = forms.DateField(
        label="Dia",
        initial=timezone.localdate,
        widget=_html5_date_input(),
    )
    farm = forms.ModelChoiceField(queryset=Farm.objects.order_by("name"), label="Finca")
    price_per_cajuela = forms.DecimalField(
        label="Pago por cajuela",
        initial=Decimal("1500"),
        min_value=0,
        max_value=999999,
        decimal_places=2,
        max_digits=10,
        widget=forms.NumberInput(
            attrs={
                "type": "number",
                "min": "0",
                "max": "999999",
                "step": "0.01",
                "inputmode": "decimal",
                "class": "counter-price-input",
                "data-counter-price": "1",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        farm_queryset = kwargs.pop("farm_queryset", None)
        harvesters = kwargs.pop("harvesters", None) or []
        super().__init__(*args, **kwargs)
        if farm_queryset is not None:
            self.fields["farm"].queryset = farm_queryset
        for harvester in harvesters:
            self.fields[f"qty_{harvester.id}"] = forms.DecimalField(
                label=harvester.get_full_name() or harvester.username,
                initial=0,
                min_value=0,
                max_value=9999,
                decimal_places=2,
                max_digits=8,
                required=False,
                widget=forms.NumberInput(
                    attrs={
                        "type": "number",
                        "min": "0",
                        "max": "9999",
                        "step": "0.25",
                        "inputmode": "decimal",
                        "class": "counter-number",
                        "data-harvester-id": str(harvester.id),
                    }
                ),
            )

    def clean(self):
        cleaned = super().clean()
        total = Decimal("0")
        has_harvester_field = False
        for name, value in cleaned.items():
            if name.startswith("qty_"):
                has_harvester_field = True
                total += value or Decimal("0")
        if has_harvester_field and total <= 0:
            raise forms.ValidationError("Registra al menos un cuarto de cajuela.")
        return cleaned

    def harvester_quantities(self):
        """Yield (harvester_id, quantity) for submitted harvester fields."""
        for name, value in self.cleaned_data.items():
            if name.startswith("qty_"):
                harvester_id = int(name[4:])
                yield harvester_id, value or 0


class CropRecordForm(forms.ModelForm):
    RECORD_MODE_PLANTA_UNICA = "planta_unica"
    RECORD_MODE_PLANTACION = "plantacion"
    RECORD_MODE_ARBOL_INDIVIDUAL = "arbol_individual"
    RECORD_MODE_CAMARA = "camara"
    RECORD_MODE_CHOICES = (
        (RECORD_MODE_CAMARA, "Camara"),
        (RECORD_MODE_PLANTA_UNICA, "Planta unica"),
        (RECORD_MODE_PLANTACION, "Plantacion"),
        (RECORD_MODE_ARBOL_INDIVIDUAL, "Arbol individual"),
    )

    record_mode = forms.ChoiceField(
        label="Tipo de registro",
        choices=RECORD_MODE_CHOICES,
        widget=forms.RadioSelect,
    )
    images = MultiFileField(
        label="Imagenes",
        required=False,
        widget=MultiFileInput(attrs={"multiple": True}),
    )
    points_json = forms.CharField(required=False, widget=forms.HiddenInput)
    area_color = forms.CharField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, **kwargs):
        farm_queryset = kwargs.pop("farm_queryset", None)
        super().__init__(*args, **kwargs)
        if farm_queryset is not None:
            self.fields["farm"].queryset = farm_queryset
        self.fields["images"].widget.attrs["accept"] = "image/*"
        self.fields["crop_name"].initial = self.fields["crop_name"].initial or "Cafe"
        self.fields["category"].label = "Tipo de planta"
        _set_today_initial(self, "planting_date")
        _set_today_initial(self, "last_pruning_date", "last_fertilization_date")
        self.fields["record_mode"].initial = self._resolve_record_mode()
        instance = getattr(self, "instance", None)
        if instance is not None and getattr(instance, "pk", None):
            if not self.fields["area_color"].initial:
                self.fields["area_color"].initial = instance.color_or_default()
            existing_points = [
                {"lat": float(p.latitude), "lon": float(p.longitude)}
                for p in instance.points.all()
            ]
            if existing_points and not self.fields["points_json"].initial:
                self.fields["points_json"].initial = json.dumps(existing_points)
        if not self.fields["area_color"].initial:
            self.fields["area_color"].initial = CropRecord.DEFAULT_AREA_COLOR

    def _resolve_record_mode(self) -> str:
        valid_modes = {choice[0] for choice in self.RECORD_MODE_CHOICES}
        if self.is_bound:
            selected_mode = (self.data.get("record_mode") or "").strip()
            if selected_mode in valid_modes:
                return selected_mode
        initial_mode = (self.initial.get("record_mode") or "").strip()
        if initial_mode in valid_modes:
            return initial_mode
        instance = getattr(self, "instance", None)
        if instance is not None and getattr(instance, "pk", None):
            if (
                instance.category == CropRecord.PlantCategory.ARBOL
                and instance.quantity == 1
            ):
                return self.RECORD_MODE_ARBOL_INDIVIDUAL
            if (
                instance.category == CropRecord.PlantCategory.PLANTA
                and instance.quantity == 1
            ):
                return self.RECORD_MODE_PLANTA_UNICA
            return self.RECORD_MODE_PLANTACION
        return ""

    def clean_record_mode(self):
        record_mode = (self.cleaned_data.get("record_mode") or "").strip()
        valid_modes = {choice[0] for choice in self.RECORD_MODE_CHOICES}
        if record_mode not in valid_modes:
            raise forms.ValidationError("Selecciona el tipo de registro.")
        return record_mode

    def clean_images(self):
        files = self.files.getlist("images")
        for uploaded in files:
            content_type = getattr(uploaded, "content_type", "")
            if content_type and not content_type.startswith("image/"):
                raise forms.ValidationError("Solo se permiten imagenes.")
        return files

    def clean(self):
        cleaned = super().clean()
        record_mode = cleaned.get("record_mode")
        latitude = cleaned.get("latitude")
        longitude = cleaned.get("longitude")
        location_detail = (cleaned.get("location_detail") or "").strip()
        if (latitude is None) != (longitude is None):
            raise forms.ValidationError(
                "La ubicacion del mapa no es valida. Selecciona un punto nuevamente."
            )
        if not location_detail:
            self.add_error("location_detail", "Selecciona o escribe la ubicacion.")
        else:
            cleaned["location_detail"] = location_detail
        if record_mode == self.RECORD_MODE_PLANTA_UNICA:
            cleaned["category"] = CropRecord.PlantCategory.PLANTA
            cleaned["quantity"] = 1
            cleaned["size"] = None
        elif record_mode == self.RECORD_MODE_ARBOL_INDIVIDUAL:
            cleaned["category"] = CropRecord.PlantCategory.ARBOL
            cleaned["quantity"] = 1
            cleaned["size"] = None
        elif record_mode == self.RECORD_MODE_PLANTACION:
            cleaned["category"] = CropRecord.PlantCategory.CULTIVO
        elif record_mode == self.RECORD_MODE_CAMARA:
            # La IA (o el usuario) define la categoría; default planta individual.
            valid_categories = {c.value for c in CropRecord.PlantCategory}
            if cleaned.get("category") not in valid_categories:
                cleaned["category"] = CropRecord.PlantCategory.PLANTA
            if cleaned["category"] != CropRecord.PlantCategory.CULTIVO:
                cleaned["quantity"] = 1
                cleaned["size"] = None
        return cleaned

    def clean_area_color(self):
        color = (self.cleaned_data.get("area_color") or "").strip()
        import re as _re
        if color and not _re.match(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$", color):
            return ""
        return color

    def _parse_points_json(self):
        raw = (self.cleaned_data.get("points_json") or "").strip()
        if not raw:
            return []
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return []
        pts = []
        if isinstance(data, list):
            for item in data:
                try:
                    lat = float(item["lat"])
                    lon = float(item["lon"])
                except (TypeError, ValueError, KeyError):
                    continue
                if -90 <= lat <= 90 and -180 <= lon <= 180:
                    pts.append((round(lat, 6), round(lon, 6)))
        return pts

    def sync_area(self, record):
        """Sincroniza las matas (puntos) y el color tras guardar el CropRecord.
        Reemplaza los puntos manuales con los del editor y recalcula el bbox.
        Debe llamarse desde la vista luego de record.save()."""
        color = self.cleaned_data.get("area_color")
        record.area_color = color or record.area_color or CropRecord.DEFAULT_AREA_COLOR

        pts = self._parse_points_json()
        if pts:
            record.points.all().delete()
            CropPoint.objects.bulk_create([
                CropPoint(
                    record=record,
                    latitude=lat,
                    longitude=lon,
                    source=CropPoint.Source.MANUAL,
                )
                for lat, lon in pts
            ])
        elif not record.points.exists() and record.latitude is not None and record.longitude is not None:
            # Fallback: una sola mata a partir del punto del mapa (modo cámara/único).
            CropPoint.objects.create(
                record=record,
                latitude=record.latitude,
                longitude=record.longitude,
                source=CropPoint.Source.MANUAL,
            )
        record.recompute_area(save=False)
        record.save(update_fields=["area_color", "area_geojson", "latitude", "longitude"])

    class Meta:
        model = CropRecord
        fields = [
            "planting_date",
            "farm",
            "crop_name",
            "species_name",
            "variety_name",
            "category",
            "phenological_stage",
            "shade_level",
            "health_status",
            "location_detail",
            "latitude",
            "longitude",
            "size",
            "quantity",
            "soil_notes",
            "last_pruning_date",
            "last_fertilization_date",
        ]
        labels = {
            "planting_date": "Dia de plantacion",
            "farm": "Finca",
            "crop_name": "Cultivo",
            "species_name": "Especie",
            "variety_name": "Variedad",
            "category": "Tipo de planta",
            "phenological_stage": "Etapa fenologica",
            "shade_level": "Nivel de sombra",
            "health_status": "Estado sanitario",
            "location_detail": "Ubicacion dentro de finca",
            "size": "Altura (m)",
            "quantity": "Cantidad",
            "soil_notes": "Notas de suelo",
            "last_pruning_date": "Ultima poda",
            "last_fertilization_date": "Ultima fertilizacion",
        }
        widgets = {
            "planting_date": _html5_date_input(),
            "location_detail": forms.HiddenInput(),
            "latitude": forms.HiddenInput(),
            "longitude": forms.HiddenInput(),
            "size": forms.NumberInput(attrs={"step": "any"}),
            "soil_notes": forms.Textarea(attrs={"rows": 3}),
            "last_pruning_date": _html5_date_input(),
            "last_fertilization_date": _html5_date_input(),
        }
