from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models.functions import Lower


class UserManager(BaseUserManager):
    def create_user(self, email: str, password: str, role: str = "customer") -> "User":
        user = self.model(email=email.strip().lower(), role=role)
        user.set_password(password)
        user.save()
        return user


class User(AbstractBaseUser):
    class Role(models.TextChoices):
        CUSTOMER = "customer"
        ORGANIZER = "organizer"

    email = models.EmailField(unique=True)
    role = models.CharField(max_length=10, choices=Role, default=Role.CUSTOMER)

    USERNAME_FIELD = "email"
    objects = UserManager()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(role__in=["customer", "organizer"]), name="user_role_valid"
            ),
            models.CheckConstraint(condition=models.Q(email=Lower("email")), name="user_email_lower_case"),
        ]
