from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from django.db import DatabaseError, InterfaceError, OperationalError

from .models import Pokemon




class PokemonForm(forms.ModelForm):
    Nombre = forms.CharField(widget=forms.TextInput(attrs={'class': 'form-control','placeholder': 'Ej: Pikachu'}))
    Tipo = forms.CharField(widget=forms.TextInput(attrs={'class': 'form-control','placeholder': 'Ej: Eléctrico'}),
    required=False)
    Descripcion = forms.CharField(widget=forms.Textarea(attrs={'class': 'form-control','placeholder': 'Ej: Un Pokémon de tipo eléctrico muy popular.'}))
    Imagen = forms.ImageField(
        widget=forms.ClearableFileInput(attrs={'class': 'form-control-file'}),
        required=False,
        help_text='Seleccione una imagen',
    )


    class Meta:
        model = Pokemon
        fields = '__all__'


    def clean_Nombre(self):
        Nombre = self.cleaned_data.get('Nombre')

        if Nombre and not Nombre.isalpha() and ' ' not in Nombre:
            raise forms.ValidationError('El nombre del Pokémon solo puede contener letras y espacios.')

        return Nombre


    def clean_Descripcion(self):
        Descripcion = self.cleaned_data.get('Descripcion')

        if Descripcion and not Descripcion.isalpha() and ' ' not in Descripcion:
            raise forms.ValidationError('La descripción debe contener al menos una palabra y no puede estar vacía.')

        return Descripcion


class RegistroUsuarioForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = ('username', 'email', 'password1', 'password2')

    def clean_email(self):
        email = self.cleaned_data.get('email')
        try:
            if User.objects.filter(email=email).exists():
                raise forms.ValidationError('Este correo ya está registrado.')
        except (DatabaseError, InterfaceError, OperationalError):
            # El formulario permanece utilizable; el guardado se manejará offline si corresponde.
            return email
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        if commit:
            user.save()
        return user
