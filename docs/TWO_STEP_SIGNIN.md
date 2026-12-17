# Two-step sign-in

After the password, FacykeOS asks for a 6-digit code from an authenticator app (Microsoft Authenticator, Google Authenticator, 1Password, Authy and others).

**Off by default.** Set `TWO_STEP_SIGNIN=true` in `.env` and restart the API.

## Turning it on for your account

Admins only. **Admin > Security > Two-step sign-in**: enter your password, add the shown key to your app, type the code it shows. You then get ten backup codes. They are shown once. Each works once.

Turning it on ends all your other sessions.

## Rules

- A code works once. One 30-second step of clock difference is accepted.
- Wrong codes count towards the same lockout as wrong passwords.
- A password reset does not remove it.
- The secret is stored encrypted with a key derived from `CLAUDEOS_SECRET_KEY`. If you change that key, app codes stop working: use a backup code, or the script below.

## Lost phone

You need **two** unused backup codes: one to sign in, a different one to turn two-step sign-in off, then set it up again. With fewer than two left (and no session still signed in), do this on the server:

```powershell
python scripts/reset_two_step.py <username>
```

Setting `TWO_STEP_SIGNIN=false` also lets everyone sign in with the password only, until it is switched on again. Sessions opened in that time stay signed in after you switch it back on. To end them, each admin signs out, signs in with a code, then turns two-step sign-in off and on again: turning it on ends every other session. An admin who never set it up can do that now (setting it up ends their other sessions), or you can run `python scripts/reset_two_step.py <username>` on the server, which ends all of that account's sessions.

## What it does not cover

- **API keys** are not sign-ins and are not asked for a code.
- **Shared accounts**, such as a public demo login: do not switch it on there, or one visitor can lock out all the others.
- It is offered to admin accounts only, and is not forced on them.
