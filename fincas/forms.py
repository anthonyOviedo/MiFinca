import json

from django import forms
from django.contrib.auth.models import User
from django.utils import timezone

from .models import CropRecord, Farm, HarvestReport, Organization, Role, Task, TaskStatus


class MultiFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class TaskStepNameForm(forms.Form):
    title = forms.CharField(label="Nombre", max_length=140)


class TaskStepFarmForm(forms.Form):
    farm = forms.ModelChoiceField(queryset=Farm.objects.order_by("name"), label="Finca")


class TaskStepDueForm(forms.Form):
    due_date = forms.DateField(
        label="Dia limite",
        widget=forms.DateInput(attrs={"type": "date"}),
    )


class TaskQuickCreateForm(forms.Form):
    title = forms.CharField(label="Nombre", max_length=140)
    farm = forms.ModelChoiceField(queryset=Farm.objects.order_by("name"), label="Finca")
    due_date = forms.DateField(
        label="Dia limite",
        widget=forms.DateInput(attrs={"type": "date"}),
    )

    def __init__(self, *args, **kwargs):
        farm_queryset = kwargs.pop("farm_queryset", None)
        super().__init__(*args, **kwargs)
        if farm_queryset is not None:
            self.fields["farm"].queryset = farm_queryset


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
    whatsapp = forms.CharField(label="WhatsApp", max_length=30, required=False)
    avatar = forms.ImageField(label="Foto de perfil", required=False, widget=forms.FileInput)
    avatar_clear = forms.BooleanField(label="Quitar foto actual", required=False)

    def __init__(self, *args, **kwargs):
        self.user = kwargs.pop("user")
        super().__init__(*args, **kwargs)
        self.fields["email"].initial = self.user.email
        self.fields["avatar"].widget.attrs["accept"] = "image/*"
        profile = getattr(self.user, "profile", None)
        if profile:
            self.fields["whatsapp"].initial = profile.whatsapp

    def save(self):
        self.user.email = self.cleaned_data.get("email", "")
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
    whatsapp = forms.CharField(label="WhatsApp", max_length=30, required=False)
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
        super().__init__(*args, **kwargs)
        if not show_organization:
            self.fields.pop("organization", None)
        elif organization_queryset is not None:
            self.fields["organization"].queryset = organization_queryset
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
            "pending_tasks",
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
            "pending_tasks": "Pendientes",
        }
        widgets = {
            "latitude": forms.NumberInput(attrs={"step": "any"}),
            "longitude": forms.NumberInput(attrs={"step": "any"}),
            "size": forms.NumberInput(attrs={"step": "any"}),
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
            self._pending_polygon = polygon_raw
        return farm

    def save_m2m(self):
        super().save_m2m()
        if hasattr(self, "_pending_polygon"):
            self._save_polygon(self.instance, self._pending_polygon)
            del self._pending_polygon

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
        super().__init__(*args, **kwargs)
        self.fields["assigned_to"].queryset = User.objects.order_by("username")
        if farm_queryset is not None:
            self.fields["farm"].queryset = farm_queryset
        if not allow_status:
            self.fields.pop("status")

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
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "scheduled_date": forms.DateInput(attrs={"type": "date"}),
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


class HarvestReportForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["farm"].queryset = Farm.objects.order_by("name")
        if not self.initial.get("report_date") and not self.data:
            self.fields["report_date"].initial = timezone.localdate()

    class Meta:
        model = HarvestReport
        fields = ["report_date", "farm", "quantity", "notes"]
        labels = {
            "report_date": "Dia",
            "farm": "Finca",
            "quantity": "Cantidad",
            "notes": "Notas",
        }
        widgets = {
            "report_date": forms.DateInput(attrs={"type": "date"}),
            "quantity": forms.NumberInput(attrs={"step": "any"}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }


class HarvestStepDateForm(forms.Form):
    report_date = forms.DateField(
        label="Dia",
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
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
        label="Cantidad",
        initial=0,
        min_value=0,
        max_value=2000,
        decimal_places=0,
        max_digits=6,
        widget=forms.NumberInput(
            attrs={
                "type": "range",
                "min": "0",
                "max": "2000",
                "step": "1",
                "class": "quantity-range",
            }
        ),
    )


class HarvestCounterStartForm(forms.Form):
    report_date = forms.DateField(
        label="Dia",
        initial=timezone.localdate,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    farm = forms.ModelChoiceField(queryset=Farm.objects.order_by("name"), label="Finca")

    def __init__(self, *args, **kwargs):
        farm_queryset = kwargs.pop("farm_queryset", None)
        super().__init__(*args, **kwargs)
        if farm_queryset is not None:
            self.fields["farm"].queryset = farm_queryset


class HarvestCounterAssignForm(forms.Form):
    harvester = forms.ModelChoiceField(
        queryset=User.objects.none(),
        label="Cosechador",
    )
    quantity = forms.DecimalField(
        label="Cajuelas",
        initial=0,
        min_value=0,
        max_value=2000,
        decimal_places=0,
        max_digits=6,
        widget=forms.NumberInput(
            attrs={
                "type": "number",
                "min": "0",
                "max": "2000",
                "step": "1",
                "class": "counter-number",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        harvester_queryset = kwargs.pop("harvester_queryset", None)
        super().__init__(*args, **kwargs)
        if harvester_queryset is not None:
            self.fields["harvester"].queryset = harvester_queryset


class CropRecordForm(forms.ModelForm):
    images = forms.FileField(
        label="Imagenes",
        required=False,
        widget=MultiFileInput(attrs={"multiple": True}),
    )

    def __init__(self, *args, **kwargs):
        farm_queryset = kwargs.pop("farm_queryset", None)
        super().__init__(*args, **kwargs)
        if farm_queryset is not None:
            self.fields["farm"].queryset = farm_queryset

    def clean_images(self):
        files = self.files.getlist("images")
        for uploaded in files:
            content_type = getattr(uploaded, "content_type", "")
            if content_type and not content_type.startswith("image/"):
                raise forms.ValidationError("Solo se permiten imagenes.")
        return files

    class Meta:
        model = CropRecord
        fields = ["planting_date", "farm", "location_detail", "size", "quantity"]
        labels = {
            "planting_date": "Dia de plantacion",
            "farm": "Finca",
            "location_detail": "Ubicacion dentro de finca",
            "size": "Tamano (m2)",
            "quantity": "Cantidad",
        }
        widgets = {
            "planting_date": forms.DateInput(attrs={"type": "date"}),
            "size": forms.NumberInput(attrs={"step": "any"}),
        }
