class BusinessConstraintException(Exception):
    """
    Raised when an automated test run encounters a known production constraint
    (such as OTP login screens, captchas, or external payment gateways)
    where execution cannot continue, but it is not a code failure.
    """
    pass
