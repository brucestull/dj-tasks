from django import forms

from .models import Area, Task


class CaptureForm(forms.Form):
    title = forms.CharField(
        max_length=200,
        label="Add to Inbox",
        widget=forms.TextInput(attrs={"placeholder": "What's on your mind?", "autocomplete": "off"}),
    )


class TaskForm(forms.ModelForm):
    """Edit a top-level task. Leaving the Inbox needs a next action."""

    class Meta:
        model = Task
        fields = [
            "title",
            "status",
            "first_step",
            "area",
            "energy",
            "estimate_minutes",
            "due_date",
            "due_is_hard",
            "is_frog",
            "notes",
        ]
        widgets = {
            "due_date": forms.DateInput(attrs={"type": "date"}),
            "notes": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["area"].queryset = Area.objects.filter(user=user, is_archived=False)

    def clean(self):
        data = super().clean()
        has_steps = self.instance.pk is not None and self.instance.steps.exists()
        if data.get("status") == Task.Status.NEXT and not data.get("first_step") and not has_steps:
            self.add_error(
                "first_step", "Write the very first step (or add steps below) before this becomes a Next task."
            )
        return data


class StepForm(forms.Form):
    title = forms.CharField(
        max_length=200, label="Add a step", widget=forms.TextInput(attrs={"placeholder": "A small, concrete action"})
    )


class AreaForm(forms.ModelForm):
    class Meta:
        model = Area
        fields = ["name", "color", "sort_order"]
        widgets = {"color": forms.TextInput(attrs={"type": "color"})}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.user = user

    def clean_name(self):
        name = self.cleaned_data["name"]
        taken = Area.objects.filter(user=self.instance.user, name__iexact=name).exclude(pk=self.instance.pk)
        if taken.exists():
            raise forms.ValidationError("You already have an area with that name.")
        return name


class NextFilterForm(forms.Form):
    """Filters for 'What can I do now?'."""

    area = forms.ModelChoiceField(queryset=Area.objects.none(), required=False, empty_label="Any area")
    energy = forms.ChoiceField(choices=[("", "Any energy")] + list(Task.Energy.choices), required=False)
    minutes = forms.IntegerField(label="Minutes I have", min_value=1, required=False)

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["area"].queryset = Area.objects.filter(user=user, is_archived=False)
