
class CustomerAlreadyExistsError(Exception):
    pass


class CustomerNotFoundError(Exception):
    pass


class WalletNotFoundError(Exception):
    pass


class KYCVerificationError(Exception):
    pass


class WalletBlockedError(Exception):
    pass


class WalletAlreadyVerifiedError(Exception):
    pass

class AgentNotFoundError(Exception):
    pass


class InvalidTopUpError(Exception):
    pass


class InsufficientFundsError(Exception):
    pass


class InvalidHoldAmountError(Exception):
    pass

class HoldNotFoundError(Exception):
    pass


class InvalidHoldStatusError(Exception):
    pass