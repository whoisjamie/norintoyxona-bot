/**
 * Minimal i18n. Uzbek is the default and the fallback.
 *
 * Deliberately not wired to the bot's locale files: those have 24 keys of
 * which only 2 are used, and inheriting that would spread a half-finished
 * system rather than fix it.
 */

import { getTelegramUser } from './telegram'

export type Lang = 'uz' | 'ru'

const dict = {
  uz: {
    appTitle: "Norin To'yxona",
    venues: "To'yxonalar",
    myBookings: 'Buyurtmalarim',
    chooseVenue: "To'yxonani tanlang",
    chooseDate: 'Sanani tanlang',
    chooseEventType: 'Tadbir turini tanlang',
    capacity: 'Sig‘imi',
    people: 'kishi',
    book: 'Band qilish',
    continue: 'Davom etish',
    confirm: 'Tasdiqlash',
    cancel: 'Bekor qilish',
    back: 'Orqaga',
    retry: 'Qayta urinish',
    loading: 'Yuklanmoqda...',
    somethingWentWrong: 'Xatolik yuz berdi',
    noBookings: 'Sizda hali buyurtma yo‘q',
    noBookingsHint: "Yangi tadbir band qilish uchun to'yxona tanlang",
    free: 'Bo‘sh',
    booked: 'Band',
    past: 'O‘tgan',
    fullName: 'To‘liq ismingiz',
    phone: 'Telefon raqamingiz',
    guestCount: 'Mehmonlar soni',
    fullNamePlaceholder: 'Ism familiyangiz',
    guestCountPlaceholder: 'Masalan: 250',
    nameTooShort: 'Ism kamida 3 ta harfdan iborat bo‘lsin',
    phoneInvalid: 'Telefon raqamini to‘liq kiriting',
    guestCountInvalid: 'Mehmonlar sonini kiriting',
    summary: 'Buyurtma tafsilotlari',
    venue: "To'yxona",
    date: 'Sana',
    eventType: 'Tadbir',
    holdWarning:
      'Sana siz uchun vaqtincha band qilinadi. Admin tasdiqlagach, depozit haqida xabar beramiz.',
    bookingCreated: 'Buyurtmangiz qabul qilindi!',
    dateTaken: 'Bu sana band qilindi. Iltimos, boshqa sana tanlang.',
    status: 'Holati',
    deposit: 'Depozit',
    depositCard: 'Karta raqami',
    depositReceiver: 'Qabul qiluvchi',
    depositAmount: 'Summa',
    depositDeadline: 'Muddat',
    copy: 'Nusxalash',
    copied: 'Nusxalandi',
    sendReceipt: 'Chek yuborish',
    payInPerson: 'Shaxsan beraman',
    paidAmount: 'To‘langan summa',
    chooseFile: 'Rasm tanlang',
    send: 'Yuborish',
    requestCancellation: 'Bekor qilishni so‘rash',
    cancellationReason: 'Sabab (ixtiyoriy)',
    confirmCancellation: 'Buyurtmani bekor qilishni so‘raysizmi?',
    messages: 'Menejer xabarlari',
    timeline: 'Tarix',
    openInTelegram: 'Bu sahifa Telegram ilovasi orqali ochilishi kerak.',
    sum: 'so‘m',
    expiresIn: 'Qolgan vaqt',
    hours: 'soat',
    minutes: 'daqiqa',
    expired: 'Muddati tugadi',
    onWaitlist: 'Navbatdasiz',
    waitlist: 'Navbat',
    joinWaitlist: 'Navbatga yozilish',
    leaveWaitlist: 'Navbatdan chiqish',
    dateTakenTitle: 'Bu sana band',
    waitlistExplain:
      'Sana bo‘shab qolsa, sizga birinchilardan bo‘lib xabar beramiz. Navbat sanani band qilmaydi — birinchi band qilgan mijoz oladi.',
    joinedWaitlist: 'Navbatga yozildingiz!',
    waitlistFreedNow: 'Bo‘shadi — band qiling!',
    waitingForDate: 'Kutilmoqda',
    noWaitlist: 'Navbatdagi sanalar yo‘q',
    price: 'Narx',
    perGuest: 'kishi uchun',
    priceFrom: 'dan',
    priceOnRequest: 'Narx: so‘rov bo‘yicha',
    estimatedTotal: 'Taxminiy summa',
    minTotalApplied: 'Eng kam paket summasi qo‘llandi',
    priceEstimateNote: 'Bu taxminiy hisob. Yakuniy summa menejer bilan kelishiladi.',
    weekendPrice: 'Dam olish kuni narxi',
    tariff: 'Tarif',
  },
  ru: {
    appTitle: 'Norin Tuykhona',
    venues: 'Залы',
    myBookings: 'Мои брони',
    chooseVenue: 'Выберите зал',
    chooseDate: 'Выберите дату',
    chooseEventType: 'Выберите тип мероприятия',
    capacity: 'Вместимость',
    people: 'чел.',
    book: 'Забронировать',
    continue: 'Продолжить',
    confirm: 'Подтвердить',
    cancel: 'Отмена',
    back: 'Назад',
    retry: 'Повторить',
    loading: 'Загрузка...',
    somethingWentWrong: 'Произошла ошибка',
    noBookings: 'У вас пока нет броней',
    noBookingsHint: 'Выберите зал, чтобы забронировать',
    free: 'Свободно',
    booked: 'Занято',
    past: 'Прошло',
    fullName: 'Ваше полное имя',
    phone: 'Номер телефона',
    guestCount: 'Количество гостей',
    fullNamePlaceholder: 'Имя и фамилия',
    guestCountPlaceholder: 'Например: 250',
    nameTooShort: 'Имя должно содержать минимум 3 символа',
    phoneInvalid: 'Введите полный номер телефона',
    guestCountInvalid: 'Укажите количество гостей',
    summary: 'Детали брони',
    venue: 'Зал',
    date: 'Дата',
    eventType: 'Мероприятие',
    holdWarning:
      'Дата будет временно закреплена за вами. После подтверждения администратором мы сообщим о депозите.',
    bookingCreated: 'Ваша бронь принята!',
    dateTaken: 'Эта дата уже занята. Пожалуйста, выберите другую.',
    status: 'Статус',
    deposit: 'Депозит',
    depositCard: 'Номер карты',
    depositReceiver: 'Получатель',
    depositAmount: 'Сумма',
    depositDeadline: 'Срок',
    copy: 'Копировать',
    copied: 'Скопировано',
    sendReceipt: 'Отправить чек',
    payInPerson: 'Оплачу лично',
    paidAmount: 'Оплаченная сумма',
    chooseFile: 'Выберите фото',
    send: 'Отправить',
    requestCancellation: 'Запросить отмену',
    cancellationReason: 'Причина (необязательно)',
    confirmCancellation: 'Запросить отмену брони?',
    messages: 'Сообщения менеджера',
    timeline: 'История',
    openInTelegram: 'Эту страницу нужно открыть через Telegram.',
    sum: 'сум',
    expiresIn: 'Осталось',
    hours: 'ч',
    minutes: 'мин',
    expired: 'Срок истёк',
    onWaitlist: 'Вы в очереди',
    waitlist: 'Очередь',
    joinWaitlist: 'Встать в очередь',
    leaveWaitlist: 'Выйти из очереди',
    dateTakenTitle: 'Эта дата занята',
    waitlistExplain:
      'Если дата освободится, вы узнаете одним из первых. Очередь не бронирует дату — её получит тот, кто забронирует первым.',
    joinedWaitlist: 'Вы в очереди!',
    waitlistFreedNow: 'Освободилась — бронируйте!',
    waitingForDate: 'Ожидание',
    noWaitlist: 'Нет дат в очереди',
    price: 'Цена',
    perGuest: 'за человека',
    priceFrom: 'от',
    priceOnRequest: 'Цена: по запросу',
    estimatedTotal: 'Примерная сумма',
    minTotalApplied: 'Применена минимальная сумма пакета',
    priceEstimateNote: 'Это примерный расчёт. Итоговая сумма согласуется с менеджером.',
    weekendPrice: 'Цена выходного дня',
    tariff: 'Тариф',
  },
} as const

export type TranslationKey = keyof (typeof dict)['uz']

function detectLang(): Lang {
  const code = getTelegramUser()?.language_code?.toLowerCase() ?? 'uz'
  return code.startsWith('ru') ? 'ru' : 'uz'
}

let current: Lang = detectLang()

export const setLang = (lang: Lang): void => {
  current = lang
}
export const getLang = (): Lang => current

export function t(key: TranslationKey): string {
  return dict[current][key] ?? dict.uz[key] ?? key
}

const MONTHS_UZ = [
  'Yanvar', 'Fevral', 'Mart', 'Aprel', 'May', 'Iyun',
  'Iyul', 'Avgust', 'Sentabr', 'Oktabr', 'Noyabr', 'Dekabr',
]
const MONTHS_RU = [
  'Январь', 'Февраль', 'Март', 'Апрель', 'Май', 'Июнь',
  'Июль', 'Август', 'Сентябрь', 'Октябрь', 'Ноябрь', 'Декабрь',
]

/** Weekday headers, Monday-first to match the bot's calendar. */
export const WEEKDAYS_UZ = ['Du', 'Se', 'Ch', 'Pa', 'Ju', 'Sh', 'Ya']
export const WEEKDAYS_RU = ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']

export const monthName = (monthIndex: number): string =>
  (current === 'ru' ? MONTHS_RU : MONTHS_UZ)[monthIndex]

export const weekdays = (): string[] =>
  current === 'ru' ? WEEKDAYS_RU : WEEKDAYS_UZ

/** "12 Dekabr 2026" — matches how the bot formats dates in messages. */
export function formatDate(iso: string): string {
  const d = new Date(`${iso}T00:00:00`)
  return `${d.getDate()} ${monthName(d.getMonth())} ${d.getFullYear()}`
}

export function formatMoney(amount: number): string {
  return `${amount.toLocaleString('ru-RU').replace(/,/g, ' ')} ${t('sum')}`
}
