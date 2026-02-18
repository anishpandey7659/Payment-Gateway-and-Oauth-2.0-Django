from django.shortcuts import redirect, render
from allauth.socialaccount.helpers import complete_social_login
from allauth.socialaccount.models import SocialLogin,SocialAccount
from allauth.account.models import EmailAddress
from django.contrib.auth import login, authenticate
from django.contrib.auth.decorators import login_required

# Create your views here.
def home(request):
    return render(request, 'app1/home.html')

def login(request):
    return render(request, 'app1/login.html')

def register(request):
    return render(request, 'app1/register.html')

@login_required(login_url='account_login')  
def dashboard(request):
    user = request.user
    
    social = SocialAccount.objects.filter(user=user).first()
    
    avatar = None
    name = None
    
    if social:
        avatar = social.extra_data.get('picture')  # google & github
        name = social.extra_data.get('name')
        
        # facebook uses different field for avatar
        if social.provider == 'facebook':
            avatar = social.extra_data.get('picture', {}).get('data', {}).get('url')
        
        # github uses different field for avatar
        if social.provider == 'github':
            avatar = social.extra_data.get('avatar_url')
            
    return render(request, 'app1/dashboard.html', {
        'user': user,
        'avatar': avatar,
        'name': name,
        'provider': social.provider if social else None,
    })

def custom_404(request, exception):
    return render(request, "app1/404.html", status=404)



def collect_email(request):
    # Reconstruct sociallogin from session
    sociallogin_data = request.session.get('sociallogin')
    if not sociallogin_data:
        return redirect('account_login')  # fallback

    sociallogin = SocialLogin.deserialize(sociallogin_data)

    if request.method == 'POST':
        email = request.POST.get('email')
        sociallogin.user.email = email
        sociallogin.user.save()

        # mark email as verified
        EmailAddress.objects.create(user=sociallogin.user, email=email, verified=True)

        # Complete the login
        complete_social_login(request, sociallogin)
        del request.session['sociallogin']  # cleanup
        return redirect('dashboard')  # or wherever you want

    return render(request, 'app1/collect_email.html')