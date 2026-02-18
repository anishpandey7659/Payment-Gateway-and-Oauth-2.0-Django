from django.shortcuts import redirect
from django.urls import reverse
from allauth.account.adapter import DefaultAccountAdapter
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter 
from allauth.account.models import EmailAddress

class MyAccountAdapter(DefaultAccountAdapter):
    def get_login_redirect_url(self, request):
        return 'dashboard'
    
class MySocialAccountAdapter(DefaultSocialAccountAdapter):
    def pre_social_login(self, request, sociallogin):
        email = sociallogin.account.extra_data.get('email')
        if not email:
            request.session['sociallogin'] = sociallogin.serialize()  
            return
        
        if sociallogin.is_existing:
            user=sociallogin.user
            email_address,created=EmailAddress.objects.get_or_create(user=user,email=email)
            if not email_address.verified:
                email_address.verified=True
                email_address.save()

    def save_user(self, request, sociallogin, form=None):
        user = super().save_user(request, sociallogin, form)
        email = user.email
        if email:
            email_address, created = EmailAddress.objects.get_or_create(user=user, email=email)
            if not email_address.verified:
                email_address.verified = True
                email_address.save()
        return user