import pytest

from src.payments.exceptions import InvalidPaymentTransitionError
from src.payments.models import Payment, apply_transition, get_state
from src.payments.models import PaymentStatus as S

VALID = [
    (S.INITIATED, S.FUNDS_HELD),
    (S.INITIATED, S.REJECTED),
    (S.FUNDS_HELD, S.SENT_TO_BILLER),
    (S.FUNDS_HELD, S.FAILED),
    (S.SENT_TO_BILLER, S.COMPLETED),
    (S.SENT_TO_BILLER, S.FAILED),
    (S.SENT_TO_BILLER, S.UNKNOWN),
    (S.UNKNOWN, S.COMPLETED),
    (S.UNKNOWN, S.FAILED),
    (S.UNKNOWN, S.SENT_TO_BILLER),
    (S.COMPLETED, S.REFUNDED),
]

INVALID = [
    (S.INITIATED, S.COMPLETED),
    (S.INITIATED, S.SENT_TO_BILLER),
    (S.FUNDS_HELD, S.COMPLETED),
    (S.SENT_TO_BILLER, S.FUNDS_HELD),
    (S.COMPLETED, S.FAILED),
    (S.FAILED, S.COMPLETED),
    (S.REJECTED, S.FUNDS_HELD),
    (S.REFUNDED, S.COMPLETED),
    (S.UNKNOWN, S.UNKNOWN),
]


@pytest.mark.parametrize("src,dst", VALID)
def test_valid_transitions(src, dst):
    payment = Payment(status=src)
    assert apply_transition(payment, dst) == src
    assert payment.status == dst


@pytest.mark.parametrize("src,dst", INVALID)
def test_invalid_transitions(src, dst):
    payment = Payment(status=src)
    with pytest.raises(InvalidPaymentTransitionError):
        apply_transition(payment, dst)
    assert payment.status == src


@pytest.mark.parametrize("final", [S.REJECTED, S.FAILED, S.REFUNDED])
def test_final_states_have_no_exit(final):
    assert get_state(final).is_final


def test_completed_at_set_on_terminal_outcome():
    payment = Payment(status=S.SENT_TO_BILLER)
    apply_transition(payment, S.COMPLETED)
    assert payment.completed_at is not None