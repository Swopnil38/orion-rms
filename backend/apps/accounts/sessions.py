"""Session keys for PIN sessions bound to a registered device (Architecture §6), and the MFA
step-up state of password sessions (PLT-02 R2)."""

PIN_DEVICE_KEY = "orion_pin_device_id"
PIN_LOCATION_KEY = "orion_pin_location_id"
# Set on password login only: "verify" (enrolled, a code is needed) or "enroll" (a role needs
# MFA and the user has not enrolled yet). While it is present the session reaches only the MFA
# endpoints. Sessions created without a password login (PIN, Django's test ``force_login``)
# never carry it.
MFA_PENDING_KEY = "orion_mfa_pending"
