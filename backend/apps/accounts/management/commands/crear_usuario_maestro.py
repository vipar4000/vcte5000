"""Crea (o repara) un usuario maestro con control total del ERP.

Un usuario maestro es superusuario de Django (acceso a /admin/ y a todos los
permisos) y además tiene el rol ADMIN del propio ERP, que es el que habilita
las pantallas sensibles (anular, borrar, contabilidad, usuarios...).

Uso en Render Shell (staging o producción):

    python manage.py crear_usuario_maestro --username direccion \
        --email direccion@rcarrogil.com --nombre "Dirección"

La contraseña se pide dos veces por teclado y no queda en ningún log ni en el
historial del shell. Si se prefiere una generada:

    python manage.py crear_usuario_maestro --username direccion --generar

Si el usuario ya existe, no se duplica: se le aseguran los permisos y, si se
indica contraseña, se actualiza.
"""
import getpass
import secrets
import string

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User


class Command(BaseCommand):
    help = 'Crea o repara un usuario maestro (superusuario + rol ADMIN).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--username', default='direccion',
            help='Nombre de usuario (por defecto: direccion).',
        )
        parser.add_argument(
            '--email', default='',
            help='Correo del usuario.',
        )
        parser.add_argument(
            '--nombre', default='',
            help='Nombre y apellidos (se separan en nombre / apellidos).',
        )
        parser.add_argument(
            '--password', default='',
            help='Contraseña (mejor no usarlo: aparece en el historial).',
        )
        parser.add_argument(
            '--generar', action='store_true',
            help='Genera una contraseña aleatoria y la muestra una sola vez.',
        )
        parser.add_argument(
            '--no-input', action='store_true',
            help='No pregunta nada: exige --password o --generar.',
        )

    def _pedir_password(self):
        while True:
            primera = getpass.getpass('Contraseña: ')
            if len(primera) < 12:
                self.stderr.write(
                    'Debe tener al menos 12 caracteres.'
                )
                continue
            segunda = getpass.getpass('Repita la contraseña: ')
            if primera != segunda:
                self.stderr.write('No coinciden. Inténtelo de nuevo.')
                continue
            return primera

    def _generar_password(self):
        alfabeto = string.ascii_letters + string.digits + '!@#$%&*+-_'
        # Sin caracteres ambiguos (l/I/1/O/0) para poder dictarla
        alfabeto = alfabeto.translate(str.maketrans('', '', 'lI1O0'))
        return ''.join(secrets.choice(alfabeto) for _ in range(20))

    def handle(self, *args, **opciones):
        username = (opciones['username'] or '').strip()
        if not username:
            raise CommandError('Indique un nombre de usuario con --username.')

        if opciones['password'] and opciones['generar']:
            raise CommandError('Use --password o --generar, no los dos.')

        password = opciones['password']
        generada = False
        if password:
            if len(password) < 12:
                raise CommandError('La contraseña debe tener 12 caracteres o más.')
        elif opciones['generar']:
            password = self._generar_password()
            generada = True
        elif opciones['no_input']:
            raise CommandError(
                'Con --no-input hay que indicar --password o --generar.'
            )
        else:
            password = self._pedir_password()

        nombre = (opciones['nombre'] or '').strip()
        partes = nombre.split() if nombre else []
        first_name = partes[0] if partes else ''
        last_name = ' '.join(partes[1:]) if len(partes) > 1 else ''

        usuario, creado = User.objects.get_or_create(
            username=username,
            defaults={
                'email': (opciones['email'] or '').strip(),
                'first_name': first_name,
                'last_name': last_name,
                'rol': 'ADMIN',
                'is_staff': True,
                'is_superuser': True,
                'is_active': True,
            },
        )

        # Aunque exista, se le aseguran los permisos de control total
        cambios = []
        for campo, valor in (
            ('rol', 'ADMIN'),
            ('is_staff', True),
            ('is_superuser', True),
            ('is_active', True),
        ):
            if getattr(usuario, campo) != valor:
                setattr(usuario, campo, valor)
                cambios.append(campo)
        if opciones['email'] and usuario.email != opciones['email'].strip():
            usuario.email = opciones['email'].strip()
            cambios.append('email')
        if first_name and usuario.first_name != first_name:
            usuario.first_name = first_name
            cambios.append('first_name')
        if last_name and usuario.last_name != last_name:
            usuario.last_name = last_name
            cambios.append('last_name')

        usuario.set_password(password)
        usuario.save()

        etiqueta = 'Creado' if creado else 'Actualizado'
        self.stdout.write(self.style.SUCCESS(
            f'[OK] {etiqueta} el usuario maestro: {usuario.username}'
            f' ({usuario.get_rol_display()})'
        ))
        self.stdout.write(
            '     Superusuario: sí · Acceso a /admin/: sí · Activo: sí'
        )
        if cambios:
            self.stdout.write(f'     Permisos ajustados: {", ".join(cambios)}')

        if generada:
            self.stdout.write(self.style.WARNING(
                '\n  Contraseña generada (apúntela ahora, no se vuelve a mostrar):'
            ))
            self.stdout.write(self.style.WARNING(f'      {password}\n'))
        else:
            self.stdout.write(
                '     La contraseña no se muestra: es la que acaba de escribir.'
            )

        self.stdout.write(
            '\n  Para entrar: https://<dominio>/erp/  (usuario y contraseña)\n'
            '  Administración técnica: https://<dominio>/admin/'
        )

        if not creado:
            self.stdout.write(
                '  Nota: el usuario ya existía; solo se han actualizado sus datos.'
            )
