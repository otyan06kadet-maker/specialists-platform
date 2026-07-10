from aiogram.fsm.state import State, StatesGroup


class CaptchaStates(StatesGroup):
    waiting_for_answer = State()


class ComplaintStates(StatesGroup):
    entering_reason = State()


class SearchSpecialistsStates(StatesGroup):
    waiting_for_city = State()


class RegistrationStates(StatesGroup):
    waiting_for_phone = State()
    waiting_for_phone_code = State()
    waiting_for_email = State()
    waiting_for_email_confirmation = State()  # ожидание перехода по ссылке


class SpecialistOnboardingStates(StatesGroup):
    waiting_for_name = State()
    waiting_for_city = State()
    waiting_for_services = State()
    waiting_for_experience = State()
    waiting_for_price = State()
    waiting_for_description = State()
    waiting_for_links = State()
    uploading_portfolio = State()
    confirming = State()


class RespondToRequestStates(StatesGroup):
    entering_message = State()
    entering_price = State()
    confirming = State()


class CreateRequestStates(StatesGroup):
    choosing_category = State()
    entering_description = State()
    entering_city = State()
    entering_deadline = State()
    entering_budget = State()
    uploading_photos = State()
    entering_contact = State()
    confirming = State()
