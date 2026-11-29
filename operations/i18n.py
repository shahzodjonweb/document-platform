"""Small explicit catalogs for the implemented operations surface."""
EN = {
'brand':'DocMaster','workspace':'Operations workspace','overview':'Overview','users':'Users','acquisition':'Acquisition','engagement':'Engagement','features':'Feature performance','revenue':'Revenue','jobs':'Processing jobs','plans':'Plans & limits','payments':'Payments','support':'Support inbox','audit':'Audit trail','system':'System health','localization':'Localization','analytics':'ANALYTICS','manage':'MANAGE','platform':'PLATFORM','signout':'Sign out','language':'Language','skip':'Skip to content','search':'Search by account or task ID','overview_title':'A clear view of your workspace.','overview_desc':'People, documents, and service health — from your actual platform activity.','date_from':'From','date_to':'Before (exclusive)','timezone':'Report timezone','channel':'Channel','locale':'Account language','environment':'Environment','production':'Production','development':'Development / test','all':'All','apply':'Apply filters','export':'Export CSV','definitions':'Metric definitions v1.0','updated':'Updated','new_users':'New users','active_users':'Active task users','completed':'Successful tasks','success_rate':'Task success rate','failed':'Failed tasks','queued':'In progress','activated':'Activated within 7 days','not_observable':'Not yet observable','unavailable':'Unavailable','new_users_chart':'New accounts over time','activity':'Recent processing activity','activity_desc':'Task metadata only. Document contents stay private.','view_all':'View all','no_data':'No activity in this period','no_data_desc':'Records will appear here as people use the platform. Check your environment and date filters.','task':'Task','feature':'Tool','account':'Account','status':'Status','created':'Created','duration':'Duration','plan':'Plan','source':'Registration channel','id':'ID','name':'Display name','rows':'records','previous':'Previous','next':'Next','user_desc':'Canonical Telegram-linked accounts. Repeat sessions do not create new registrations.','job_desc':'Inspect task state without opening private files.','acquisition_desc':'Verified registration facts, grouped using the report timezone.','engagement_desc':'Meaningful task activity and mature signup cohorts. Passive page views are excluded.','feature_desc':'Real attempts and outcomes, grouped by tool. Canceled and no-op tasks are excluded from success rates.','revenue_desc':'Payment reporting requires an authoritative confirmed-payment ledger.','plans_desc':'Server-owned limits. Edits here apply immediately to everyone on the plan and are recorded in the audit trail.','file_limit':'File limit','page_limit':'Pages / task','concurrency':'Concurrent tasks','not_set':'Not configured','free':'Free','support_desc':'Requests from customers. Status changes are recorded in the audit trail.','subject':'Subject','category':'Category','message':'Message','reason':'Reason for change','resolve':'Resolve case','reopen':'Reopen case','open':'Open','resolved':'Resolved','saved':'Change saved and audited.','reason_required':'Provide a reason between 5 and 1000 characters.','audit_desc':'An append-only record of staff actions and identifiable data exports.','actor':'Staff actor','action':'Action','target':'Target','system_desc':'Live database diagnostics. Worker or provider connectivity is not inferred from queue counts.','stored_files':'Retained file records','storage':'Stored bytes','expired_pending':'Expired files awaiting cleanup','outbox_pending':'Pending job events','deliveries_waiting':'Bot files waiting over 2 minutes','glyphs_dropped':'AI documents with characters no font could draw (this period)','cleanup_note':'Run the documented cleanup command on a regular schedule. Expired assets are inaccessible before physical deletion.','worker_note':'Worker heartbeat monitoring: not configured. Queue counts are measured database state.','login_title':'Your operations workspace.','login_desc':'Sign in with your staff username and password. Customer sign-in cannot access this workspace.','username':'Staff username','password':'Password','code':'Authenticator code','signin':'Sign in securely','dev_login':'Open local staff workspace','dev_note':'Local development only. Uses a separate staff session and shows real local records.','invalid_login':'Sign-in failed. Check your username and password.','rate_limit':'Too many attempts. Try again in 15 minutes.','local_only':'This action is available only in explicit local development.','private':'Private by default','staff':'Staff','retention':'Retention','expires':'Expires','total':'Total','attempts':'Attempts','succeeded':'Succeeded','canceled':'Canceled','no_op':'No reduction','running':'Processing','pending':'Pending','ready':'Ready','failed_status':'Failed','queued_status':'Queued','success_definition':'Succeeded / (succeeded + failed) in the selected task cohort. No-ops and cancellations are excluded.','new_definition':'Distinct canonical accounts created in the selected time window. Test data is excluded in Production.','active_definition':'Distinct accounts with an accepted task in the selected window.','completed_definition':'Succeeded atomic jobs created in the selected time window.','back':'Back','profile':'Account profile','amount':'Amount','private_note':'Staff can open documents on this account. Every download is audited.','current_plan':'Assigned plan (not a paid-subscriber metric)','latency':'Processing latency','median':'Median','p95':'95th percentile','locale_desc':'Translation key coverage for the operations interface. Automated parity is not professional language-review signoff.','keys':'Keys','coverage':'Key coverage','review':'Language review','pending_review':'Pending human review','report_table':'Chart data table','notice_test':'You are viewing development/test records. They are excluded from production reports.','overview_short':'Your workspace at a glance','gated':'Release gated','feature_catalog':'Feature catalog','implemented':'Local capability','not_released':'Not released','quote':'Quote','engine':'Engine','error':'Error code','consumed':'Consumed','reserved':'Reserved','remaining':'Remaining','support_detail':'Support case','permissions':'Permissions','no_private':'Opening a customer document is recorded in the audit trail.','updated_definition':'Computed at request time from transactional database records.','assign_plan':'Assign a plan','assign_plan_note':'Not a payment: this never appears in revenue, and any paid subscription stays underneath and returns when the assignment ends.','assigned_by_staff':'Assigned by staff','paid_plan':'Paid subscription','plan_duration':'Days (blank = until removed)','clear_plan':'Remove assignment','effective_limits':'Limits in force','files':'Documents','files_desc':'Every download is recorded in the audit trail.','file_name':'File','size':'Size','open_file':'Open','file_reason':'Reason for opening this document','no_files':'This account has no stored documents.','edit_plan':'Edit limits','plan_edit_note':'Applies to everyone on this plan, immediately and without a deploy.','seed_value':'Default','reset_plan':'Restore defaults','edited':'Changed','save_changes':'Save changes','no_limit':'No limit'}
RU_VALUES = {
'workspace':'Рабочее пространство','overview':'Обзор','users':'Пользователи','acquisition':'Привлечение','engagement':'Активность','features':'Использование функций','revenue':'Доходы','jobs':'Обработка файлов','plans':'Тарифы и лимиты','payments':'Платежи','support':'Обращения','audit':'Журнал действий','system':'Состояние системы','localization':'Локализация','analytics':'АНАЛИТИКА','manage':'УПРАВЛЕНИЕ','platform':'ПЛАТФОРМА','signout':'Выйти','language':'Язык','skip':'К содержимому','search':'Поиск по ID','overview_title':'Всё о работе вашей платформы.','overview_desc':'Пользователи, документы и состояние сервиса — на основе реальных данных.','date_from':'С даты','date_to':'До даты (не включая)','timezone':'Часовой пояс отчёта','channel':'Канал','locale':'Язык пользователя','environment':'Среда','production':'Рабочая','development':'Разработка / тест','all':'Все','apply':'Применить','export':'Экспорт CSV','definitions':'Определения метрик v1.0','updated':'Обновлено','new_users':'Новые пользователи','active_users':'Активные пользователи','completed':'Успешные задачи','success_rate':'Доля успешных задач','failed':'Ошибки','queued':'В обработке','activated':'Активация за 7 дней','not_observable':'Ещё не наблюдаемо','unavailable':'Недоступно','new_users_chart':'Новые аккаунты по дням','activity':'Последние задачи','activity_desc':'Только метаданные. Содержимое документов остаётся приватным.','view_all':'Показать все','no_data':'Нет данных за этот период','no_data_desc':'Записи появятся при использовании платформы. Проверьте среду и период.','task':'Задача','feature':'Инструмент','account':'Аккаунт','status':'Статус','created':'Создано','duration':'Длительность','plan':'Тариф','source':'Канал регистрации','name':'Имя','rows':'записей','previous':'Назад','next':'Далее','user_desc':'Единые аккаунты Telegram. Повторные сеансы не считаются регистрацией.','job_desc':'Состояние задач без доступа к приватным файлам.','acquisition_desc':'Подтверждённые регистрации в часовом поясе отчёта.','engagement_desc':'Активность по задачам и зрелые когорты. Просмотры страниц исключены.','feature_desc':'Попытки и результаты по инструментам. Отмены и задачи без изменений исключены из доли успеха.','revenue_desc':'Финансовые отчёты требуют подтверждённого платёжного реестра.','plans_desc':'Серверные лимиты. Изменения применяются сразу ко всем на тарифе и записываются в журнал.','file_limit':'Размер файла','page_limit':'Страниц на задачу','concurrency':'Параллельные задачи','not_set':'Не настроено','support_desc':'Обращения пользователей. Изменения статуса записываются в журнал.','subject':'Тема','category':'Категория','message':'Сообщение','reason':'Причина изменения','resolve':'Закрыть обращение','reopen':'Открыть повторно','open':'Открыто','resolved':'Закрыто','saved':'Изменение сохранено в журнале.','reason_required':'Укажите причину: от 5 до 1000 символов.','audit_desc':'Неизменяемый журнал действий сотрудников и экспорта персональных данных.','actor':'Сотрудник','action':'Действие','target':'Объект','system_desc':'Диагностика базы данных. Число задач не подтверждает доступность обработчиков.','stored_files':'Сохранённые файлы','storage':'Объём в байтах','expired_pending':'Ожидают удаления','outbox_pending':'Неотправленные события','deliveries_waiting':'Файлы бота в ожидании дольше 2 минут','glyphs_dropped':'ИИ-документы с символами, которых нет в шрифте (за период)','cleanup_note':'Регулярно запускайте очистку. Истёкшие файлы недоступны до физического удаления.','worker_note':'Мониторинг обработчиков не настроен. Очередь отражает данные базы.','login_title':'Панель управления.','login_desc':'Войдите с логином и паролем сотрудника. Вход клиента не даёт доступа.','username':'Логин сотрудника','password':'Пароль','code':'Код аутентификатора','signin':'Войти','dev_login':'Открыть локальную панель','dev_note':'Только для локальной разработки. Отдельный сеанс и реальные локальные данные.','invalid_login':'Не удалось войти. Проверьте логин и пароль.','rate_limit':'Слишком много попыток. Повторите через 15 минут.','local_only':'Доступно только в режиме локальной разработки.','private':'Приватность по умолчанию','staff':'Сотрудник','retention':'Хранение','expires':'Срок хранения','total':'Всего','attempts':'Попытки','succeeded':'Успешно','canceled':'Отменено','no_op':'Без уменьшения','running':'Обработка','pending':'Ожидание','ready':'Готово','failed_status':'Ошибка','queued_status':'В очереди','success_definition':'Успешные / (успешные + ошибки) среди выбранных задач. Отмены исключены.','new_definition':'Уникальные аккаунты, созданные за период. Тестовые данные исключены из рабочей среды.','active_definition':'Уникальные аккаунты с принятой задачей за период.','completed_definition':'Успешные отдельные задачи, созданные за период.','back':'Назад','profile':'Профиль аккаунта','amount':'Количество','private_note':'Сотрудник может открывать документы этого аккаунта. Каждое скачивание фиксируется.','current_plan':'Назначенный тариф (не показатель платных подписок)','latency':'Время обработки','median':'Медиана','p95':'95-й процентиль','locale_desc':'Полнота ключей интерфейса. Автоматическая проверка не заменяет языковую редактуру.','keys':'Ключи','coverage':'Полнота ключей','review':'Проверка языка','pending_review':'Ожидает проверки','report_table':'Таблица данных графика','notice_test':'Показаны тестовые записи. Они исключены из рабочих отчётов.','overview_short':'Главное о платформе','gated':'Выпуск заблокирован','feature_catalog':'Каталог функций','implemented':'Локальная возможность','not_released':'Не выпущено','quote':'Расчёт','engine':'Обработчик','error':'Код ошибки','consumed':'Использовано','reserved':'Зарезервировано','remaining':'Осталось','support_detail':'Обращение','permissions':'Права доступа','no_private':'Открытие документа клиента записывается в журнал аудита.','updated_definition':'Вычислено по актуальным данным базы при запросе.','assign_plan':'Назначить тариф','assign_plan_note':'Это не платёж: в доходы не попадает, а платная подписка сохраняется и вернётся после окончания назначения.','assigned_by_staff':'Назначено сотрудником','paid_plan':'Платная подписка','plan_duration':'Дней (пусто = до отмены)','clear_plan':'Убрать назначение','effective_limits':'Действующие лимиты','files':'Документы','files_desc':'Каждое скачивание записывается в журнал.','file_name':'Файл','size':'Размер','open_file':'Открыть','file_reason':'Причина открытия документа','no_files':'В этом аккаунте нет сохранённых документов.','edit_plan':'Изменить лимиты','plan_edit_note':'Применяется ко всем на этом тарифе сразу, без развёртывания.','seed_value':'По умолчанию','reset_plan':'Вернуть стандартные','edited':'Изменён','save_changes':'Сохранить изменения','no_limit':'Без лимита'}
UZ_VALUES = {
'workspace':'Boshqaruv maydoni','overview':'Umumiy ko‘rinish','users':'Foydalanuvchilar','acquisition':'Yangi foydalanuvchilar','engagement':'Faollik','features':'Vositalar samaradorligi','revenue':'Daromad','jobs':'Fayl vazifalari','plans':'Tariflar va limitlar','payments':'To‘lovlar','support':'Yordam so‘rovlari','audit':'Amallar jurnali','system':'Tizim holati','localization':'Tillar','analytics':'TAHLIL','manage':'BOSHQARUV','platform':'PLATFORMA','signout':'Chiqish','language':'Til','skip':'Asosiy qismga o‘tish','search':'Hisob yoki vazifa ID bo‘yicha qidirish','overview_title':'Platformangiz haqida aniq ma’lumot.','overview_desc':'Foydalanuvchilar, hujjatlar va xizmat holati — haqiqiy ma’lumotlar asosida.','date_from':'Boshlanish','date_to':'Tugash (kiritilmaydi)','timezone':'Hisobot vaqt mintaqasi','channel':'Kanal','locale':'Foydalanuvchi tili','environment':'Muhit','production':'Ishchi muhit','development':'Dasturlash / sinov','all':'Barchasi','apply':'Qo‘llash','export':'CSV yuklab olish','definitions':'Ko‘rsatkich ta’riflari v1.0','updated':'Yangilangan','new_users':'Yangi foydalanuvchilar','active_users':'Faol foydalanuvchilar','completed':'Muvaffaqiyatli vazifalar','success_rate':'Muvaffaqiyat ulushi','failed':'Xatolar','queued':'Jarayonda','activated':'7 kun ichida faollashgan','not_observable':'Hali kuzatib bo‘lmaydi','unavailable':'Mavjud emas','new_users_chart':'Kunlar bo‘yicha yangi hisoblar','activity':'So‘nggi vazifalar','activity_desc':'Faqat metama’lumot. Hujjat mazmuni maxfiy qoladi.','view_all':'Barchasini ko‘rish','no_data':'Bu davrda faollik yo‘q','no_data_desc':'Platforma ishlatilganda yozuvlar paydo bo‘ladi. Muhit va davrni tekshiring.','task':'Vazifa','feature':'Vosita','account':'Hisob','status':'Holat','created':'Yaratilgan','duration':'Davomiylik','plan':'Tarif','source':'Ro‘yxatdan o‘tish kanali','name':'Ko‘rinadigan ism','rows':'yozuv','previous':'Oldingi','next':'Keyingi','user_desc':'Telegram bilan bog‘langan yagona hisoblar. Qayta kirish yangi ro‘yxatdan o‘tish hisoblanmaydi.','job_desc':'Maxfiy fayllarni ochmasdan vazifa holatini tekshiring.','acquisition_desc':'Tasdiqlangan ro‘yxatdan o‘tishlar hisobot vaqt mintaqasida.','engagement_desc':'Vazifa faolligi va yetilgan guruhlar. Sahifa ko‘rishlar hisobga olinmaydi.','feature_desc':'Vositalar bo‘yicha haqiqiy urinish va natijalar. Bekor qilingan vazifalar muvaffaqiyat ulushiga kirmaydi.','revenue_desc':'Moliyaviy hisobotlar uchun tasdiqlangan to‘lovlar jurnali zarur.','plans_desc':'Server limitlari. Bu yerdagi o‘zgarish tarifdagi barchaga darhol qo‘llanadi va jurnalga yoziladi.','file_limit':'Fayl hajmi','page_limit':'Vazifadagi sahifalar','concurrency':'Bir vaqtdagi vazifalar','not_set':'Sozlanmagan','support_desc':'Foydalanuvchi so‘rovlari. Holat o‘zgarishi jurnalga yoziladi.','subject':'Mavzu','category':'Toifa','message':'Xabar','reason':'O‘zgarish sababi','resolve':'So‘rovni yopish','reopen':'Qayta ochish','open':'Ochiq','resolved':'Yopilgan','saved':'O‘zgarish saqlandi va jurnalga yozildi.','reason_required':'5 dan 1000 belgigacha sabab kiriting.','audit_desc':'Xodim amallari va shaxsiy ma’lumot eksportining o‘zgarmas jurnali.','actor':'Xodim','action':'Amal','target':'Obyekt','system_desc':'Ma’lumotlar bazasi diagnostikasi. Navbat soni ishlovchi xizmat holatini bildirmaydi.','stored_files':'Saqlangan fayllar','storage':'Baytlardagi hajm','expired_pending':'O‘chirishni kutayotgan fayllar','outbox_pending':'Kutilayotgan hodisalar','deliveries_waiting':'2 daqiqadan ortiq kutayotgan bot fayllari','glyphs_dropped':'Shriftda yo‘q belgilari bor AI hujjatlar (shu davrda)','cleanup_note':'Tozalash buyrug‘ini muntazam bajaring. Muddati tugagan fayllar o‘chirilishdan oldin ham ochilmaydi.','worker_note':'Ishlovchi xizmat monitoringi sozlanmagan. Navbat bazadagi haqiqiy holatdir.','login_title':'Boshqaruv maydoningiz.','login_desc':'Xodim logini va paroli bilan kiring. Mijoz hisobi bu maydonga kira olmaydi.','username':'Xodim logini','password':'Parol','code':'Autentifikator kodi','signin':'Xavfsiz kirish','dev_login':'Mahalliy boshqaruvni ochish','dev_note':'Faqat mahalliy dasturlash uchun. Alohida xodim seansi va haqiqiy mahalliy yozuvlar.','invalid_login':'Kirish amalga oshmadi. Login va parolni tekshiring.','rate_limit':'Urinishlar juda ko‘p. 15 daqiqadan keyin qaytaring.','local_only':'Faqat mahalliy dasturlash muhitida ishlaydi.','private':'Maxfiylik standart holat','staff':'Xodim','retention':'Saqlash muddati','expires':'Muddati tugaydi','total':'Jami','attempts':'Urinishlar','succeeded':'Bajarildi','canceled':'Bekor qilindi','no_op':'Hajm kamaymadi','running':'Qayta ishlanmoqda','pending':'Kutilmoqda','ready':'Tayyor','failed_status':'Xato','queued_status':'Navbatda','success_definition':'Bajarilgan / (bajarilgan + xatolar). Bekor qilingan va o‘zgarmagan vazifalar kiritilmaydi.','new_definition':'Davr ichida yaratilgan yagona hisoblar. Ishchi muhitda sinov hisoblari chiqariladi.','active_definition':'Davr ichida qabul qilingan vazifasi bor yagona hisoblar.','completed_definition':'Davr ichida yaratilgan muvaffaqiyatli vazifalar.','back':'Orqaga','profile':'Hisob ma’lumotlari','amount':'Miqdor','private_note':'Xodim bu hisobdagi hujjatlarni ocha oladi. Har bir yuklab olish jurnalga yoziladi.','current_plan':'Belgilangan tarif (pullik obuna ko‘rsatkichi emas)','latency':'Ishlov berish vaqti','median':'Mediana','p95':'95-persentil','locale_desc':'Interfeys kalitlari qamrovi. Avtomatik tekshiruv professional til tahririni almashtirmaydi.','keys':'Kalitlar','coverage':'Kalitlar qamrovi','review':'Til tekshiruvi','pending_review':'Mutaxassis tekshiruvi kutilmoqda','report_table':'Grafik ma’lumotlari jadvali','notice_test':'Sinov yozuvlari ko‘rsatilmoqda. Ular ishchi hisobotlarga kiritilmaydi.','overview_short':'Platforma haqida asosiy ma’lumot','gated':'Chiqarish yopiq','feature_catalog':'Imkoniyatlar katalogi','implemented':'Mahalliy imkoniyat','not_released':'Chiqarilmagan','quote':'Hisob-kitob','engine':'Ishlovchi dvigatel','error':'Xato kodi','consumed':'Sarflangan','reserved':'Band qilingan','remaining':'Qolgan','support_detail':'Yordam so‘rovi','permissions':'Ruxsatlar','no_private':'Mijoz hujjatini ochish audit jurnaliga yoziladi.','updated_definition':'So‘rov vaqtida bazaning haqiqiy yozuvlaridan hisoblandi.','assign_plan':'Tarif belgilash','assign_plan_note':'Bu to‘lov emas: daromadga kirmaydi, pullik obuna esa ostida saqlanib, muddat tugagach qaytadi.','assigned_by_staff':'Xodim tomonidan belgilangan','paid_plan':'Pullik obuna','plan_duration':'Kun (bo‘sh = bekor qilinmaguncha)','clear_plan':'Belgilashni bekor qilish','effective_limits':'Amaldagi limitlar','files':'Hujjatlar','files_desc':'Har bir yuklab olish jurnalga yoziladi.','file_name':'Fayl','size':'Hajmi','open_file':'Ochish','file_reason':'Ushbu hujjatni ochish sababi','no_files':'Bu hisobda saqlangan hujjat yo‘q.','edit_plan':'Limitlarni tahrirlash','plan_edit_note':'Ushbu tarifdagi barchaga darhol, deploysiz qo‘llanadi.','seed_value':'Standart','reset_plan':'Standartga qaytarish','edited':'O‘zgartirilgan','save_changes':'O‘zgarishlarni saqlash','no_limit':'Cheksiz'}
# Brand, ID, version and Free are product identifiers and intentionally identical.
IDENTICAL = {'brand', 'id', 'free'}
CATALOGS = {'en': EN, 'ru': {**{k:EN[k] for k in IDENTICAL}, **RU_VALUES}, 'uz': {**{k:EN[k] for k in IDENTICAL}, **UZ_VALUES}}
for locale, values in CATALOGS.items():
    if values.keys() != EN.keys():
        raise RuntimeError(f'Operations locale {locale} key mismatch: {EN.keys() ^ values.keys()}')


def get_locale(request):
    locale = request.GET.get('lang', request.COOKIES.get('ops_locale', 'en'))
    return locale if locale in CATALOGS else 'en'

CATALOGS["en"]["integrations"]="Integrations"
CATALOGS["uz"]["integrations"]="Integratsiyalar"
CATALOGS["ru"]["integrations"]="Интеграции"

CATALOGS["en"]["theme"]="Dark theme"
CATALOGS["uz"]["theme"]="Tungi mavzu"
CATALOGS["ru"]["theme"]="Тёмная тема"

CATALOGS["en"].update(reply="Reply to customer",send_reply="Save reply")
CATALOGS["uz"].update(reply="Mijozga javob",send_reply="Javobni saqlash")
CATALOGS["ru"].update(reply="Ответ клиенту",send_reply="Сохранить ответ")

CATALOGS["en"]["days"]="days"
CATALOGS["uz"]["days"]="kun"
CATALOGS["ru"]["days"]="дней"

CATALOGS["en"].update(cancel_task="Cancel queued task")
CATALOGS["uz"].update(cancel_task="Navbatdagi vazifani bekor qilish")
CATALOGS["ru"].update(cancel_task="Отменить задачу в очереди")

CATALOGS['en']['ai_usage'] = 'AI token usage'
CATALOGS['uz']['ai_usage'] = 'AI token sarfi'
CATALOGS['ru']['ai_usage'] = 'Расход токенов ИИ'

# AI requests: what customers asked the AI for and what it made.
CATALOGS['en'].update(
    generations='AI requests',
    gen_intro='What customers asked the AI for and what it made. Kept for {days} days, then deleted. Opening a request is recorded in the audit log.',
    gen_who='Customer: name, username or Telegram ID', gen_words='Words in the request', gen_all_services='All services',
    gen_document='PDF document', gen_slides='Slides', gen_cv='CV', gen_when='When', gen_customer='Customer', gen_service='Service',
    gen_request='Request', gen_result='Result', gen_open='Open', gen_revised='Change',
    gen_prompt='What they asked for', gen_revision='What they asked to change', gen_original='Their first request',
    gen_outline='Outline', gen_sources='Files they attached', gen_questions='Practice questions', gen_language='Language',
    gen_format='Format', gen_channel='Made in', gen_task='Task', gen_kept_until='Kept until {date}',
    gen_document_title='The document', gen_download='Download', gen_page='Page {n} of {count}',
    gen_previous_page='Previous page', gen_next_page='Next page', gen_no_preview='No page preview for slides — download the file to look at it.',
    gen_no_output='The task finished, but no document was kept.', gen_running='The document is still being made.',
    gen_failed='The task did not finish ({code}), so there is no document.',
    gen_none='No AI requests here', gen_none_desc='Requests appear once a customer starts making an AI document.',
    gen_customer_recent='AI requests',
)
CATALOGS['uz'].update(
    generations='AI so‘rovlari',
    gen_intro='Mijozlar AI’dan nima so‘ragani va u nima yaratgani. {days} kun saqlanadi, keyin o‘chiriladi. So‘rovni ochish audit jurnaliga yoziladi.',
    gen_who='Mijoz: ism, username yoki Telegram ID', gen_words='So‘rovdagi so‘zlar', gen_all_services='Barcha xizmatlar',
    gen_document='PDF hujjat', gen_slides='Taqdimot', gen_cv='CV (rezyume)', gen_when='Qachon', gen_customer='Mijoz', gen_service='Xizmat',
    gen_request='So‘rov', gen_result='Natija', gen_open='Ochish', gen_revised='O‘zgartirish',
    gen_prompt='Nima so‘ragan', gen_revision='Nimani o‘zgartirishni so‘ragan', gen_original='Birinchi so‘rovi',
    gen_outline='Reja', gen_sources='Biriktirgan fayllari', gen_questions='Mashq savollari', gen_language='Til',
    gen_format='Format', gen_channel='Qayerda', gen_task='Vazifa', gen_kept_until='{date} gacha saqlanadi',
    gen_document_title='Hujjat', gen_download='Yuklab olish', gen_page='{count} sahifadan {n}-sahifa',
    gen_previous_page='Oldingi sahifa', gen_next_page='Keyingi sahifa', gen_no_preview='Taqdimot uchun sahifa ko‘rinishi yo‘q — ko‘rish uchun faylni yuklab oling.',
    gen_no_output='Vazifa tugadi, lekin hujjat saqlanmadi.', gen_running='Hujjat hali tayyorlanmoqda.',
    gen_failed='Vazifa tugamadi ({code}), shuning uchun hujjat yo‘q.',
    gen_none='Bu yerda AI so‘rovlari yo‘q', gen_none_desc='Mijoz AI hujjat yaratishni boshlaganda so‘rovlar shu yerda paydo bo‘ladi.',
    gen_customer_recent='AI so‘rovlari',
)
CATALOGS['ru'].update(
    generations='Запросы к ИИ',
    gen_intro='Что клиенты просили у ИИ и что он создал. Хранится {days} дней, затем удаляется. Открытие запроса записывается в журнал аудита.',
    gen_who='Клиент: имя, username или Telegram ID', gen_words='Слова в запросе', gen_all_services='Все сервисы',
    gen_document='PDF-документ', gen_slides='Презентация', gen_cv='Резюме', gen_when='Когда', gen_customer='Клиент', gen_service='Сервис',
    gen_request='Запрос', gen_result='Результат', gen_open='Открыть', gen_revised='Правка',
    gen_prompt='Что попросили', gen_revision='Что попросили изменить', gen_original='Первый запрос',
    gen_outline='План', gen_sources='Приложенные файлы', gen_questions='Вопросы для практики', gen_language='Язык',
    gen_format='Формат', gen_channel='Где создан', gen_task='Задача', gen_kept_until='Хранится до {date}',
    gen_document_title='Документ', gen_download='Скачать', gen_page='Страница {n} из {count}',
    gen_previous_page='Предыдущая страница', gen_next_page='Следующая страница', gen_no_preview='Для презентаций нет предпросмотра — скачайте файл, чтобы посмотреть.',
    gen_no_output='Задача завершилась, но документ не сохранён.', gen_running='Документ ещё создаётся.',
    gen_failed='Задача не завершилась ({code}), документа нет.',
    gen_none='Здесь нет запросов к ИИ', gen_none_desc='Запросы появятся, когда клиент начнёт создавать AI-документ.',
    gen_customer_recent='Запросы к ИИ',
)
assert CATALOGS['en'].keys() == CATALOGS['uz'].keys() == CATALOGS['ru'].keys()

# The redesigned frame and the Today, Users, Support and Plans screens.
CATALOGS['en'].update(
    today='Today', today_desc='What happened since midnight, and what is waiting for you.',
    today_new_users='New users', today_active_users='Active users', today_tasks='Tasks today',
    today_ai_documents='AI documents', today_received="So'm received", yesterday='Yesterday',
    today_payments='Card payments to review', today_payments_none='Nothing to review',
    today_support='Support questions open', today_support_none='Inbox is clear',
    today_failed='Failed tasks today', today_failed_none='No failures today',
    oldest_waiting='Oldest waiting', open_list='Open the list', queue_now='In the queue',
    file_storage='File storage', storage_ok='Working', storage_problem='Needs attention',
    customers='Customers', money='Money', product='Product', settings='Settings',
    nav_support='Support', nav_analytics='Analytics', nav_tasks='Tasks',
    waiting='waiting', menu='Menu', close='Close', cancel='Cancel',
    find_customer='Find a customer: name, @username or Telegram ID', search_button='Search',
    period='Period', filters='Filters', last_7='7 days', last_30='30 days', last_90='90 days',
    results_for='Results for', joined_in_period='Joined in this period', clear_search='Clear search',
    no_users='No customers found', no_users_desc='Try a name, @username or Telegram ID. Searches cover every account.',
    tasks_in_period='Tasks in this period',
    support_open='Open', support_waiting_customer='Waiting for customer', support_resolved='Resolved', support_all='All',
    waiting_customer='Waiting for customer', received='Received', replies='Replies',
    support_none='Nothing here', support_none_desc='Questions customers send from the app and the bot arrive here.',
    conversation='Conversation', reply_placeholder='Write to the customer…',
    changes='Changes',
    joined='Joined', tab_overview='Overview', tab_tasks='Tasks', completed_at='Finished',
    payments_desc='Card transfers waiting for your check come first. Approve only after the money shows in your bank app.',
    not_for_sale='Not for sale',
    group_price='Price', group_weekly='Weekly limits', group_task='Each task', group_ai='AI documents', group_saved='Saved items',
    field_weekly_ai_documents='AI documents a week', field_weekly_file_jobs='File tasks a week',
    field_edits_per_file='AI edits per file',
    lane_title='Editor lane today', lane_used='{seconds}\u00a0s of\u00a0{budget}\u00a0s',
    week_title='This week', week_used='{n} used', week_used_of='{used} of {limit} used · {left}\u00a0left', week_resets='New week:',
    field_price_uzs="Price, so'm / 30 days", field_discount_price_uzs="Discounted price, so'm / 30 days",
    field_discount_until='Discount valid until (last day, Tashkent)',
    no_discount='No discount', discount_until='until {date}', discount_ended='Discount ended',
    field_yearly_price_uzs="Yearly price, so'm / 365 days (paid at once)", no_yearly='Monthly only',
    yearly_line="Yearly: {price} so'm · {per_month} so'm a month · −{percent}%", term_year='1 year',
    field_max_file_mib='File size, MB', field_max_pages_per_job='Pages per task', field_concurrent_jobs='Tasks at once',
    field_max_ai_source_pages='Source pages', field_max_ai_source_files='Source files',
    field_max_deck_images='Photos per deck', field_max_ai_input_tokens='Input tokens',
    field_max_generated_pdf_pages='PDF pages made', field_max_generated_slides='Slides made',
    field_saved_workflows='Saved workflows', field_saved_teacher_templates='Teacher templates',
)
CATALOGS['uz'].update(
    today='Bugun', today_desc='Yarim tundan beri nima bo‘ldi va sizni nima kutmoqda.',
    today_new_users='Yangi foydalanuvchilar', today_active_users='Faol foydalanuvchilar', today_tasks='Bugungi vazifalar',
    today_ai_documents='AI hujjatlar', today_received="Tushgan so'm", yesterday='Kecha',
    today_payments='Tekshiriladigan karta to‘lovlari', today_payments_none='Tekshiradigan narsa yo‘q',
    today_support='Ochiq murojaatlar', today_support_none='Hammasiga javob berilgan',
    today_failed='Bugun xato bilan tugaganlar', today_failed_none='Bugun xato yo‘q',
    oldest_waiting='Eng uzoq kutayotgani', open_list='Ro‘yxatni ochish', queue_now='Navbatda',
    file_storage='Fayl ombori', storage_ok='Ishlayapti', storage_problem='E’tibor kerak',
    customers='Mijozlar', money='Pul', product='Mahsulot', settings='Sozlamalar',
    nav_support='Yordam', nav_analytics='Analitika', nav_tasks='Vazifalar',
    waiting='kutmoqda', menu='Menyu', close='Yopish', cancel='Bekor qilish',
    find_customer='Mijozni topish: ism, @username yoki Telegram ID', search_button='Qidirish',
    period='Davr', filters='Filtrlar', last_7='7 kun', last_30='30 kun', last_90='90 kun',
    results_for='Natijalar:', joined_in_period='Shu davrda qo‘shilganlar', clear_search='Qidiruvni tozalash',
    no_users='Mijoz topilmadi', no_users_desc='Ism, @username yoki Telegram ID bilan urinib ko‘ring. Qidiruv barcha hisoblarni qamraydi.',
    tasks_in_period='Shu davrdagi vazifalar',
    support_open='Ochiq', support_waiting_customer='Mijoz javobi kutilmoqda', support_resolved='Hal qilingan', support_all='Hammasi',
    waiting_customer='Mijoz javobi kutilmoqda', received='Kelgan', replies='Javoblar',
    support_none='Bu yerda hech narsa yo‘q', support_none_desc='Mijozlar ilova va botdan yuborgan savollar shu yerga keladi.',
    conversation='Yozishma', reply_placeholder='Mijozga yozing…',
    changes='O‘zgarishlar',
    joined='Qo‘shilgan', tab_overview='Umumiy', tab_tasks='Vazifalar', completed_at='Tugagan',
    payments_desc='Tekshiruvingizni kutayotgan karta o‘tkazmalari birinchi turadi. Pul bank ilovangizda ko‘ringandan keyingina tasdiqlang.',
    not_for_sale='Sotuvda emas',
    group_price='Narx', group_weekly='Haftalik limitlar', group_task='Har bir vazifa', group_ai='AI hujjatlar', group_saved='Saqlanganlar',
    field_weekly_ai_documents='Haftasiga AI hujjatlar', field_weekly_file_jobs='Haftasiga fayl vazifalari',
    field_edits_per_file='Har bir fayl uchun AI tahrirlar',
    lane_title='Muharrir navbati bugun', lane_used='{budget}\u00a0soniyadan {seconds}\u00a0soniya',
    week_title='Bu hafta', week_used='{n} ta ishlatilgan', week_used_of='{limit}\u00a0tadan {used}\u00a0tasi ishlatilgan · {left}\u00a0ta\u00a0qoldi', week_resets='Yangi hafta:',
    field_price_uzs="Narx, so'm / 30 kun", field_discount_price_uzs="Chegirmali narx, so'm / 30 kun",
    field_discount_until='Chegirma amal qiladi (oxirgi kun, Toshkent vaqti)',
    no_discount='Chegirma yo‘q', discount_until='{date}gacha', discount_ended='Chegirma tugagan',
    field_yearly_price_uzs="Yillik narx, so'm / 365 kun (bir yo‘la to‘lanadi)", no_yearly='Faqat oylik',
    yearly_line="Yillik: {price} so'm · oyiga {per_month} so'm · −{percent}%", term_year='1 yil',
    field_max_file_mib='Fayl hajmi, MB', field_max_pages_per_job='Bir vazifadagi sahifalar', field_concurrent_jobs='Bir vaqtdagi vazifalar',
    field_max_ai_source_pages='Manba sahifalari', field_max_ai_source_files='Manba fayllari',
    field_max_deck_images='Taqdimotdagi rasmlar', field_max_ai_input_tokens='Kiruvchi tokenlar',
    field_max_generated_pdf_pages='Yaratiladigan PDF sahifalari', field_max_generated_slides='Yaratiladigan slaydlar',
    field_saved_workflows='Saqlangan jarayonlar', field_saved_teacher_templates='O‘qituvchi shablonlari',
)
CATALOGS['ru'].update(
    today='Сегодня', today_desc='Что произошло с полуночи и что ждёт вашего ответа.',
    today_new_users='Новые пользователи', today_active_users='Активные пользователи', today_tasks='Задачи сегодня',
    today_ai_documents='ИИ-документы', today_received='Получено сумов', yesterday='Вчера',
    today_payments='Платежи картой на проверку', today_payments_none='Проверять нечего',
    today_support='Открытые обращения', today_support_none='Все обращения разобраны',
    today_failed='Ошибки сегодня', today_failed_none='Сегодня без ошибок',
    oldest_waiting='Дольше всех ждёт', open_list='Открыть список', queue_now='В очереди',
    file_storage='Хранилище файлов', storage_ok='Работает', storage_problem='Нужно внимание',
    customers='Клиенты', money='Деньги', product='Продукт', settings='Настройки',
    nav_support='Поддержка', nav_analytics='Аналитика', nav_tasks='Задачи',
    waiting='ждут', menu='Меню', close='Закрыть', cancel='Отмена',
    find_customer='Найти клиента: имя, @username или Telegram ID', search_button='Найти',
    period='Период', filters='Фильтры', last_7='7 дней', last_30='30 дней', last_90='90 дней',
    results_for='Результаты по запросу', joined_in_period='Пришли за этот период', clear_search='Сбросить поиск',
    no_users='Клиенты не найдены', no_users_desc='Попробуйте имя, @username или Telegram ID. Поиск идёт по всем аккаунтам.',
    tasks_in_period='Задачи за период',
    support_open='Открытые', support_waiting_customer='Ждём клиента', support_resolved='Решённые', support_all='Все',
    waiting_customer='Ждём клиента', received='Получено', replies='Ответы',
    support_none='Здесь пусто', support_none_desc='Сюда приходят вопросы, которые клиенты отправляют из приложения и бота.',
    conversation='Переписка', reply_placeholder='Напишите клиенту…',
    changes='Изменения',
    joined='С нами с', tab_overview='Обзор', tab_tasks='Задачи', completed_at='Завершена',
    payments_desc='Сначала — переводы на карту, которые ждут вашей проверки. Подтверждайте, только когда деньги видны в банковском приложении.',
    not_for_sale='Не продаётся',
    group_price='Цена', group_weekly='Недельные лимиты', group_task='Одна задача', group_ai='ИИ-документы', group_saved='Сохранённое',
    field_weekly_ai_documents='ИИ-документов в неделю', field_weekly_file_jobs='Задач с файлами в неделю',
    field_edits_per_file='ИИ-правок на файл',
    lane_title='Очередь редактора сегодня', lane_used='{seconds}\u00a0с из\u00a0{budget}\u00a0с',
    week_title='Эта неделя', week_used='использовано: {n}', week_used_of='использовано {used} из\u00a0{limit} · осталось\u00a0{left}', week_resets='Новая неделя:',
    field_price_uzs='Цена, сум / 30 дней', field_discount_price_uzs='Цена со скидкой, сум / 30 дней',
    field_discount_until='Скидка действует до (последний день, Ташкент)',
    no_discount='Без скидки', discount_until='до {date}', discount_ended='Скидка закончилась',
    field_yearly_price_uzs='Цена за год, сум / 365 дней (оплата сразу)', no_yearly='Только помесячно',
    yearly_line='За год: {price} сум · {per_month} сум в месяц · −{percent}%', term_year='1 год',
    field_max_file_mib='Размер файла, МБ', field_max_pages_per_job='Страниц в задаче', field_concurrent_jobs='Задач одновременно',
    field_max_ai_source_pages='Страниц источников', field_max_ai_source_files='Файлов-источников',
    field_max_deck_images='Фото в презентации', field_max_ai_input_tokens='Входных токенов',
    field_max_generated_pdf_pages='Страниц PDF на выходе', field_max_generated_slides='Слайдов на выходе',
    field_saved_workflows='Сохранённые сценарии', field_saved_teacher_templates='Шаблоны учителя',
)
# Prices and the weekly limits are each plan's own; every other limit is one
# value for all three plans, and the plan form says so beside those fields.
CATALOGS['en'].update(
    applies_to_every_plan='Applies to every plan',
    plan_edit_note='Takes effect immediately, without a deploy. The price, the discount and the weekly limits are set '
                   'for this plan only; every other limit applies to every plan. A discount needs both a discounted '
                   'price and its last day, ends at the end of that day (Tashkent time), and customers see the regular '
                   'price struck through beside it.')
CATALOGS['uz'].update(
    applies_to_every_plan='Barcha tariflarga qo‘llanadi',
    plan_edit_note='Darhol, deploysiz qo‘llanadi. Narx, chegirma va haftalik limitlar faqat shu tarif uchun, qolgan '
                   'limitlar esa barcha tariflarga qo‘llanadi. Chegirma uchun chegirmali narx ham, oxirgi kun ham kerak; '
                   'u o‘sha kun oxirida (Toshkent vaqti bilan) tugaydi, mijozlar esa yonida ustiga chizilgan odatdagi '
                   'narxni ko‘radi.')
CATALOGS['ru'].update(
    applies_to_every_plan='Применяется ко всем тарифам',
    plan_edit_note='Применяется сразу, без развёртывания. Цена, скидка и недельные лимиты задаются только для этого '
                   'тарифа, остальные лимиты применяются ко всем тарифам. Для скидки нужны и цена со скидкой, и её '
                   'последний день; она заканчивается в конце этого дня (по Ташкенту), а клиенты видят рядом '
                   'зачёркнутую обычную цену.')
CATALOGS['en'].update(send_reply='Send reply', overview='Overview')
CATALOGS['uz'].update(send_reply='Javob yuborish')
CATALOGS['ru'].update(send_reply='Отправить ответ')
CATALOGS['en'].update(no_payments='No card payments from this customer.')
CATALOGS['uz'].update(no_payments='Bu mijozdan karta to‘lovlari yo‘q.')
CATALOGS['ru'].update(no_payments='Платежей картой от этого клиента нет.')
CATALOGS['en'].update(this_computer='this computer')
CATALOGS['uz'].update(this_computer='shu kompyuter')
CATALOGS['ru'].update(this_computer='этот компьютер')

# The plans screen in the bot: who opened it, from where, and what came next.
CATALOGS['en'].update(
    plans_screen='Plans screen',
    plans_screen_desc='Every time someone opened the plans in the bot, where from, and what they did after.',
    plans_people='People who looked', plans_people_definition='Accounts that opened the plans at least once in the period.',
    plans_views='Views', plans_views_definition='Every opening counts, repeats included. A double tap is one.',
    plans_people_col='People', plans_daily='Views per day', plans_day='Day',
    plans_started='Started a payment', plans_started_definition='Opened a card-transfer request or an inPAY payment after their first look.',
    plans_paid='Paid', plans_paid_definition='A card transfer you approved, or an inPAY payment received, after their first look. Refunded payments are left out.',
    plans_of_people='{n}% of the people who looked',
    plans_by_source='Where it was opened from', plans_by_plan='Their plan at the time',
    plans_viewers='Who looked most recently', plans_viewers_desc='Up to 50 people, latest first. Views are counted in the period.',
    plans_last_view='Last look', plans_last_source='Opened from', plans_payment='Payment',
    plans_payment_started='Started', plans_payment_paid='Paid',
    plans_identity_hidden='The list of who looked is shown to staff who can open customer accounts.',
    plans_none='No one opened the plans in this period',
    plans_none_desc='A look appears here as soon as someone opens the plans in the bot. Check the environment and channel filters.',
    plans_from_menu='Main menu', plans_from_account='Account screen', plans_from_command='/plans or /buy, typed or a link in a message',
    plans_from_limit='A used-up limit', plans_from_channels='Channel request', plans_from_notice='A message from the bot',
    plans_from_subscription='Subscription screen', plans_from_payment='Back from a payment',
    plans_from_other='Other or an old button',
)
CATALOGS['uz'].update(
    plans_screen='Tariflar sahifasi',
    plans_screen_desc='Botda tariflar har safar ochilgani, qayerdan ochilgani va keyin nima qilingani.',
    plans_people='Ko‘rgan odamlar', plans_people_definition='Davr ichida tariflarni kamida bir marta ochgan hisoblar.',
    plans_views='Ko‘rishlar', plans_views_definition='Har bir ochilish hisoblanadi, takrorlari ham. Tugmani ketma-ket ikki marta bosish bitta ko‘rish sanaladi.',
    plans_people_col='Odamlar', plans_daily='Kunlik ko‘rishlar', plans_day='Kun',
    plans_started='To‘lovni boshlaganlar', plans_started_definition='Birinchi ko‘rishdan keyin karta o‘tkazmasi so‘rovini yoki inPAY to‘lovini ochgan.',
    plans_paid='To‘laganlar', plans_paid_definition='Birinchi ko‘rishdan keyin siz tasdiqlagan karta o‘tkazmasi yoki qabul qilingan inPAY to‘lovi. Qaytarilgan to‘lovlar hisobga olinmaydi.',
    plans_of_people='Ko‘rganlarning {n}%',
    plans_by_source='Qayerdan ochilgan', plans_by_plan='O‘sha paytdagi tarifi',
    plans_viewers='Yaqinda ko‘rganlar', plans_viewers_desc='Ko‘pi bilan 50 kishi, eng so‘nggilari yuqorida. Ko‘rishlar shu davr bo‘yicha.',
    plans_last_view='Oxirgi ko‘rish', plans_last_source='Qayerdan ochgan', plans_payment='To‘lov',
    plans_payment_started='Boshlagan', plans_payment_paid='To‘lagan',
    plans_identity_hidden='Kim ko‘rgani ro‘yxati mijoz hisoblarini ocha oladigan xodimlarga ko‘rsatiladi.',
    plans_none='Bu davrda tariflarni hech kim ochmadi',
    plans_none_desc='Kimdir botda tariflarni ochishi bilan shu yerda ko‘rinadi. Muhit va kanal filtrlarini tekshiring.',
    plans_from_menu='Bosh menyu', plans_from_account='Hisob sahifasi', plans_from_command='/plans yoki /buy: yozib yoki xabardagi havola orqali',
    plans_from_limit='Tugagan limit', plans_from_channels='Kanalga a’zo bo‘lish so‘rovi', plans_from_notice='Botdan kelgan xabar',
    plans_from_subscription='Obuna sahifasi', plans_from_payment='To‘lovdan orqaga',
    plans_from_other='Boshqa yoki eski tugma',
)
CATALOGS['ru'].update(
    plans_screen='Экран тарифов',
    plans_screen_desc='Каждое открытие тарифов в боте: откуда их открыли и что сделали потом.',
    plans_people='Посмотрели тарифы', plans_people_definition='Аккаунты, открывшие тарифы хотя бы раз за период.',
    plans_views='Просмотры', plans_views_definition='Считается каждое открытие, повторные тоже. Двойное нажатие считается за одно.',
    plans_people_col='Люди', plans_daily='Просмотры по дням', plans_day='День',
    plans_started='Начали оплату', plans_started_definition='Открыли заявку на перевод с карты или платёж inPAY после первого просмотра.',
    plans_paid='Оплатили', plans_paid_definition='Перевод с карты, который вы подтвердили, или полученный платёж inPAY после первого просмотра. Возвраты не учитываются.',
    plans_of_people='{n}% от посмотревших',
    plans_by_source='Откуда открыли', plans_by_plan='Тариф в тот момент',
    plans_viewers='Кто смотрел недавно', plans_viewers_desc='До 50 человек, сначала последние. Просмотры — за период.',
    plans_last_view='Последний просмотр', plans_last_source='Откуда открыли', plans_payment='Оплата',
    plans_payment_started='Начата', plans_payment_paid='Прошла',
    plans_identity_hidden='Список посмотревших видят сотрудники, которым доступны аккаунты клиентов.',
    plans_none='За этот период тарифы никто не открывал',
    plans_none_desc='Просмотр появится здесь, как только кто-то откроет тарифы в боте. Проверьте фильтры среды и канала.',
    plans_from_menu='Главное меню', plans_from_account='Экран аккаунта', plans_from_command='/plans или /buy: вручную или ссылкой в сообщении',
    plans_from_limit='Исчерпанный лимит', plans_from_channels='Просьба подписаться на канал', plans_from_notice='Сообщение от бота',
    plans_from_subscription='Экран подписки', plans_from_payment='Назад с экрана оплаты',
    plans_from_other='Другое или старая кнопка',
)
# Posts: messages the owner sends to the bot's users (operations/post_views.py).
CATALOGS['en'].update(
    posts='Posts',
    posts_intro='Messages you send to the bot’s users. A view is a tap on the button under the post: Telegram does not tell a bot who read its messages.',
    post_new='New post', post_none='No posts yet',
    post_none_desc='Write one, check who it reaches, send yourself a test, then send it.',
    post_compose_intro='Saved as a draft first: nothing is sent until you check who it reaches and confirm.',
    post_when='Created', post_text='Text', post_audience='Audience', post_status='Status',
    post_delivered='Delivered', post_viewed='Viewed', post_open='Open', post_image='Image', post_details='Post',
    post_text_hint='Plain text, sent exactly as written. Up to 4096 characters, or 1024 with an image.',
    post_image_hint='Optional. JPEG, PNG or WebP, up to 5 MB.',
    post_button='Button', post_button_default='👌 Got it — in each person’s language',
    post_button_hint='Optional. A tap on it is what counts as a view. Left empty, it says “👌 Got it”, or “🎁 Invite friends” when it opens Invite friends, in each person’s language.',
    post_button_default_invite='🎁 Invite friends — in each person’s language',
    post_button_action='When the button is tapped',
    post_button_action_thanks='Says thanks, and the button goes away',
    post_button_action_invite='Opens Invite friends, and the button stays',
    post_people='Usernames or Telegram IDs',
    post_people_hint='Only for “Specific people”: @username, t.me link or Telegram ID, separated by commas, spaces or new lines. Up to 500.',
    post_create='Save draft',
    post_audience_everyone='Everyone', post_audience_free='Free users', post_audience_plus='Plus users',
    post_audience_premium='Premium users', post_audience_paid='All paid users', post_audience_usernames='Specific people',
    post_status_draft='Draft', post_status_sending='Sending', post_status_sent='Sent', post_status_stopped='Stopped',
    post_recipient_pending='Waiting', post_recipient_retrying='Retrying', post_recipient_sending='Sending',
    post_recipient_delivered='Delivered', post_recipient_failed='Failed', post_recipient_blocked='Blocked the bot',
    post_recipient_skipped='Not sent',
    post_saved_created='Draft saved. Check who it reaches, send yourself a test, then send it.',
    post_saved_sent='Sending has started.', post_saved_test='Test queued: it arrives within a few seconds.',
    post_saved_stopped='Sending stopped. What already arrived stays.', post_saved_discarded='Draft deleted.',
    post_reach='Will reach', post_reach_desc='Counted now and again when you send. Test accounts and people who asked to be deleted are left out.',
    post_waiting='{n} still on the way', post_viewed_share='{n}% of delivered', post_not_reached='Not reached',
    post_not_reached_desc='Blocked the bot or never started it, failed after retries, or stopped before sending.',
    post_progress='Progress', post_started='Started', post_finished='Finished',
    post_paused='Paused: Telegram asked the bot to slow down, or Telegram or the image could not be reached. Sending tries again at',
    post_send='Send post', post_send_confirm='Send this post now? People it reaches: {n}.',
    post_send_note='Up to 20 messages a second, so a large audience takes a while. You can stop it; what has arrived stays.',
    post_stop='Stop sending', post_discard='Delete draft',
    post_resend='Send again', post_resend_confirm='Send this post again? People it reaches now: {n}.',
    post_resend_note='Everyone in its audience gets it again, including people who already have it. It goes out as a new post with its own numbers; this post keeps its own.',
    post_saved_resent='Sent again as a new post: these are its numbers.',
    post_repeat='Repeat', post_repeat_of='Repeat of the post from', post_repeats='Sent again',
    post_error_not_finished='Only a post that finished sending or was stopped can be sent again.',
    post_error_resending='A repeat of this post is going out now or just went out. Wait until it finishes.',
    post_error_image_missing='The post’s image is gone, so it cannot be sent again. Write it as a new post.',
    post_preview_title='Who it reaches', post_entry='Entered', post_person='Person', post_found='Found',
    post_not_found='No bot user', post_invalid='Not a username or ID', post_ambiguous_short='Check',
    post_ambiguous='Several accounts have had this username; the newest is used. Use the Telegram ID to be sure.',
    post_test='Send a test', post_test_person='Your @username or Telegram ID',
    post_test_hint='You must have started the bot. Tests are never counted; if you are in the audience, the test counts as your copy.',
    post_test_button='Send test',
    post_people_title='People', post_show_viewed='Viewed', post_show_not_viewed='Delivered, not viewed',
    post_show_not_reached='Not reached', post_viewed_at='Viewed', post_delivered_at='Delivered', post_nobody='Nobody here yet.',
    post_error_text_required='Write the text of the post.',
    post_error_text_too_long='The text is too long: 4096 characters at most, or 1024 with an image.',
    post_error_button_too_long='The button is too long: 64 characters at most.',
    post_error_button_action_invalid='Choose what the button does.',
    post_error_audience_invalid='Choose who the post goes to.',
    post_error_people_required='Add at least one @username or Telegram ID.',
    post_error_people_unused='You listed people but chose another audience. Choose “Specific people” or clear the list.',
    post_error_people_too_many='That is more than 500 people. Choose an audience instead.',
    post_error_image_invalid='The image could not be read. Use a JPEG, PNG or WebP picture.',
    post_error_image_too_large='The image is too large: 5 MB at most.',
    post_error_image_shape='Telegram does not send images more than 20 times longer than they are wide. Crop it and try again.',
    post_error_not_draft='This post has already been sent.', post_error_not_sending='This post is not being sent.',
    post_error_audience_empty='Nobody to send it to: the audience is empty right now.',
    post_error_test_not_found='No bot user has that username or ID.',
    post_error_not_found='This post no longer exists.', post_error_generic='That did not work. Try again.',
)
CATALOGS['uz'].update(
    posts='Postlar',
    posts_intro='Bot foydalanuvchilariga yuboradigan xabarlaringiz. Ko‘rish — post ostidagi tugmani bosish: Telegram botga xabarni kim o‘qiganini aytmaydi.',
    post_new='Yangi post', post_none='Hali post yo‘q',
    post_none_desc='Post yozing, kimga borishini tekshiring, o‘zingizga sinov yuboring, keyin yuboring.',
    post_compose_intro='Avval qoralama sifatida saqlanadi: kimga borishini tekshirib tasdiqlamaguningizcha hech narsa yuborilmaydi.',
    post_when='Yaratilgan', post_text='Matn', post_audience='Auditoriya', post_status='Holat',
    post_delivered='Yetkazildi', post_viewed='Ko‘rildi', post_open='Ochish', post_image='Rasm', post_details='Post',
    post_text_hint='Oddiy matn, qanday yozilgan bo‘lsa shunday yuboriladi. 4096 belgigacha, rasm bilan 1024 belgigacha.',
    post_image_hint='Ixtiyoriy. JPEG, PNG yoki WebP, 5 MB gacha.',
    post_button='Tugma', post_button_default='👌 Tushunarli — har kimga o‘z tilida',
    post_button_hint='Ixtiyoriy. Tugmani bosish ko‘rish deb hisoblanadi. Bo‘sh qolsa, “👌 Tushunarli” deyiladi, taklif oynasini ochadigan postda esa “🎁 Do‘stlarni taklif qilish” — har kimga o‘z tilida.',
    post_button_default_invite='🎁 Do‘stlarni taklif qilish — har kimga o‘z tilida',
    post_button_action='Tugma bosilganda',
    post_button_action_thanks='Rahmat aytadi va tugma yo‘qoladi',
    post_button_action_invite='“Do‘stlarni taklif qilish” oynasini ochadi, tugma qoladi',
    post_people='Username yoki Telegram ID',
    post_people_hint='Faqat «Aniq odamlar» uchun: @username, t.me havola yoki Telegram ID — vergul, bo‘sh joy yoki yangi qator bilan. 500 tagacha.',
    post_create='Qoralamani saqlash',
    post_audience_everyone='Hamma', post_audience_free='Bepul foydalanuvchilar', post_audience_plus='Plus foydalanuvchilar',
    post_audience_premium='Premium foydalanuvchilar', post_audience_paid='Barcha pullik foydalanuvchilar', post_audience_usernames='Aniq odamlar',
    post_status_draft='Qoralama', post_status_sending='Yuborilmoqda', post_status_sent='Yuborildi', post_status_stopped='To‘xtatildi',
    post_recipient_pending='Navbatda', post_recipient_retrying='Qayta urinish', post_recipient_sending='Yuborilmoqda',
    post_recipient_delivered='Yetkazildi', post_recipient_failed='Xato', post_recipient_blocked='Botni bloklagan',
    post_recipient_skipped='Yuborilmadi',
    post_saved_created='Qoralama saqlandi. Kimga borishini tekshiring, o‘zingizga sinov yuboring, keyin yuboring.',
    post_saved_sent='Yuborish boshlandi.', post_saved_test='Sinov navbatga qo‘yildi: bir necha soniyada keladi.',
    post_saved_stopped='Yuborish to‘xtatildi. Yetib borganlari qoladi.', post_saved_discarded='Qoralama o‘chirildi.',
    post_reach='Boradi', post_reach_desc='Hozir sanaladi va yuborganda qayta sanaladi. Test hisoblari va o‘chirishni so‘raganlar kirmaydi.',
    post_waiting='{n} tasi hali yo‘lda', post_viewed_share='yetkazilganlarning {n}%', post_not_reached='Yetmadi',
    post_not_reached_desc='Botni bloklagan yoki ishga tushirmagan, urinishlardan keyin xato bergan yoki yuborishdan oldin to‘xtatilgan.',
    post_progress='Jarayon', post_started='Boshlangan', post_finished='Tugagan',
    post_paused='To‘xtab turibdi: Telegram botdan sekinlashni so‘radi yoki Telegram yoki rasmga ulanib bo‘lmadi. Yuborish qayta urinadigan vaqt:',
    post_send='Postni yuborish', post_send_confirm='Post hozir yuborilsinmi? Qabul qiluvchilar: {n}.',
    post_send_note='Soniyasiga 20 tagacha xabar, shuning uchun katta auditoriyaga vaqt ketadi. To‘xtatish mumkin; yetib borganlari qoladi.',
    post_stop='Yuborishni to‘xtatish', post_discard='Qoralamani o‘chirish',
    post_resend='Qayta yuborish', post_resend_confirm='Post yana yuborilsinmi? Hozir qabul qiluvchilar: {n}.',
    post_resend_note='Auditoriyadagi hamma uni yana oladi, avval olganlar ham. U o‘z hisobi bilan yangi post bo‘lib yuboriladi; bu postning hisobi o‘zida qoladi.',
    post_saved_resent='Yangi post bo‘lib qayta yuborildi: bu uning hisobi.',
    post_repeat='Takror', post_repeat_of='Takrorlangan post', post_repeats='Qayta yuborilgan',
    post_error_not_finished='Faqat yuborilib bo‘lgan yoki to‘xtatilgan postni qayta yuborish mumkin.',
    post_error_resending='Bu postning takrori hozir yuborilmoqda yoki hozirgina yuborildi. Tugashini kuting.',
    post_error_image_missing='Post rasmi topilmadi, shuning uchun uni qayta yuborib bo‘lmaydi. Yangi post sifatida yozing.',
    post_preview_title='Kimga boradi', post_entry='Kiritilgan', post_person='Odam', post_found='Topildi',
    post_not_found='Bunday bot foydalanuvchisi yo‘q', post_invalid='Username ham, ID ham emas', post_ambiguous_short='Tekshiring',
    post_ambiguous='Bu username bir nechta hisobda bo‘lgan; eng yangisi olinadi. Aniq bo‘lishi uchun Telegram ID dan foydalaning.',
    post_test='Sinov yuborish', post_test_person='Sizning @username yoki Telegram ID',
    post_test_hint='Botni ishga tushirgan bo‘lishingiz kerak. Sinovlar hisoblanmaydi; auditoriyada bo‘lsangiz, sinov sizning nusxangiz bo‘ladi.',
    post_test_button='Sinovni yuborish',
    post_people_title='Odamlar', post_show_viewed='Ko‘rganlar', post_show_not_viewed='Yetkazilgan, ko‘rilmagan',
    post_show_not_reached='Yetmaganlar', post_viewed_at='Ko‘rgan vaqti', post_delivered_at='Yetkazilgan vaqti', post_nobody='Hozircha hech kim yo‘q.',
    post_error_text_required='Post matnini yozing.',
    post_error_text_too_long='Matn juda uzun: ko‘pi bilan 4096 belgi, rasm bilan 1024 belgi.',
    post_error_button_too_long='Tugma juda uzun: ko‘pi bilan 64 belgi.',
    post_error_button_action_invalid='Tugma nima qilishini tanlang.',
    post_error_audience_invalid='Post kimga borishini tanlang.',
    post_error_people_required='Kamida bitta @username yoki Telegram ID kiriting.',
    post_error_people_unused='Odamlarni yozdingiz, lekin boshqa auditoriyani tanladingiz. «Aniq odamlar»ni tanlang yoki ro‘yxatni tozalang.',
    post_error_people_too_many='Bu 500 kishidan ko‘p. Buning o‘rniga auditoriyani tanlang.',
    post_error_image_invalid='Rasmni o‘qib bo‘lmadi. JPEG, PNG yoki WebP rasm yuklang.',
    post_error_image_too_large='Rasm juda katta: ko‘pi bilan 5 MB.',
    post_error_image_shape='Telegram eni bo‘yidan 20 martadan ko‘p farq qiladigan rasmni yubormaydi. Rasmni qirqib, qayta urinib ko‘ring.',
    post_error_not_draft='Bu post allaqachon yuborilgan.', post_error_not_sending='Bu post yuborilmayapti.',
    post_error_audience_empty='Yuboradigan odam yo‘q: auditoriya hozir bo‘sh.',
    post_error_test_not_found='Bunday username yoki ID li bot foydalanuvchisi yo‘q.',
    post_error_not_found='Bu post endi mavjud emas.', post_error_generic='Bajarilmadi. Qayta urinib ko‘ring.',
)
CATALOGS['ru'].update(
    posts='Посты',
    posts_intro='Сообщения, которые вы отправляете пользователям бота. Просмотр — это нажатие кнопки под постом: Telegram не сообщает боту, кто прочитал сообщение.',
    post_new='Новый пост', post_none='Постов пока нет',
    post_none_desc='Напишите пост, проверьте, кому он уйдёт, отправьте себе тест, затем отправьте.',
    post_compose_intro='Сначала сохраняется черновик: ничего не отправится, пока вы не проверите получателей и не подтвердите.',
    post_when='Создан', post_text='Текст', post_audience='Аудитория', post_status='Статус',
    post_delivered='Доставлено', post_viewed='Просмотрено', post_open='Открыть', post_image='Картинка', post_details='Пост',
    post_text_hint='Обычный текст, отправляется как написан. До 4096 символов, с картинкой — до 1024.',
    post_image_hint='Необязательно. JPEG, PNG или WebP, до 5 МБ.',
    post_button='Кнопка', post_button_default='👌 Понятно — на языке каждого',
    post_button_hint='Необязательно. Нажатие на неё и считается просмотром. Если оставить пустой, будет «👌 Понятно», а у поста, открывающего «Пригласить друзей», — «🎁 Пригласить друзей», на языке каждого.',
    post_button_default_invite='🎁 Пригласить друзей — на языке каждого',
    post_button_action='При нажатии на кнопку',
    post_button_action_thanks='Благодарит, и кнопка исчезает',
    post_button_action_invite='Открывает «Пригласить друзей», кнопка остаётся',
    post_people='Юзернеймы или Telegram ID',
    post_people_hint='Только для «Конкретных людей»: @username, ссылка t.me или Telegram ID через запятую, пробел или с новой строки. До 500.',
    post_create='Сохранить черновик',
    post_audience_everyone='Все', post_audience_free='Бесплатные пользователи', post_audience_plus='Пользователи Plus',
    post_audience_premium='Пользователи Premium', post_audience_paid='Все платные пользователи', post_audience_usernames='Конкретные люди',
    post_status_draft='Черновик', post_status_sending='Отправляется', post_status_sent='Отправлен', post_status_stopped='Остановлен',
    post_recipient_pending='В очереди', post_recipient_retrying='Повтор', post_recipient_sending='Отправляется',
    post_recipient_delivered='Доставлено', post_recipient_failed='Ошибка', post_recipient_blocked='Заблокировал бота',
    post_recipient_skipped='Не отправлено',
    post_saved_created='Черновик сохранён. Проверьте получателей, отправьте себе тест, затем отправьте.',
    post_saved_sent='Отправка началась.', post_saved_test='Тест в очереди: придёт через несколько секунд.',
    post_saved_stopped='Отправка остановлена. Доставленное остаётся.', post_saved_discarded='Черновик удалён.',
    post_reach='Получат', post_reach_desc='Считается сейчас и ещё раз при отправке. Тестовые аккаунты и попросившие удаления не входят.',
    post_waiting='{n} ещё в пути', post_viewed_share='{n}% от доставленных', post_not_reached='Не дошло',
    post_not_reached_desc='Заблокировали бота или не запускали его, ошибка после повторов или остановлено до отправки.',
    post_progress='Ход отправки', post_started='Начата', post_finished='Завершена',
    post_paused='Пауза: Telegram попросил бота притормозить или Telegram либо картинка недоступны. Следующая попытка в',
    post_send='Отправить пост', post_send_confirm='Отправить пост сейчас? Получателей: {n}.',
    post_send_note='До 20 сообщений в секунду, поэтому большой аудитории нужно время. Можно остановить; доставленное останется.',
    post_stop='Остановить отправку', post_discard='Удалить черновик',
    post_resend='Отправить снова', post_resend_confirm='Отправить пост снова? Получателей сейчас: {n}.',
    post_resend_note='Его снова получат все из аудитории, включая тех, у кого он уже есть. Он уйдёт новым постом со своей статистикой; у этого поста статистика останется своя.',
    post_saved_resent='Отправлено снова новым постом: это его статистика.',
    post_repeat='Повтор', post_repeat_of='Повтор поста от', post_repeats='Отправлен снова',
    post_error_not_finished='Снова отправить можно только пост, отправка которого закончена или остановлена.',
    post_error_resending='Повтор этого поста уже отправляется или только что отправлен. Дождитесь окончания.',
    post_error_image_missing='Картинка поста пропала, поэтому его нельзя отправить снова. Создайте новый пост.',
    post_preview_title='Кому уйдёт', post_entry='Введено', post_person='Человек', post_found='Найдено',
    post_not_found='Нет такого пользователя бота', post_invalid='Не юзернейм и не ID', post_ambiguous_short='Проверьте',
    post_ambiguous='Этот юзернейм был у нескольких аккаунтов; берётся самый новый. Чтобы не ошибиться, укажите Telegram ID.',
    post_test='Отправить тест', post_test_person='Ваш @username или Telegram ID',
    post_test_hint='Вы должны были запустить бота. Тесты не считаются; если вы в аудитории, тест засчитается как ваша копия.',
    post_test_button='Отправить тест',
    post_people_title='Люди', post_show_viewed='Просмотрели', post_show_not_viewed='Доставлено, не просмотрено',
    post_show_not_reached='Не дошло', post_viewed_at='Просмотрено', post_delivered_at='Доставлено', post_nobody='Пока никого.',
    post_error_text_required='Напишите текст поста.',
    post_error_text_too_long='Текст слишком длинный: не больше 4096 символов, с картинкой — 1024.',
    post_error_button_too_long='Кнопка слишком длинная: не больше 64 символов.',
    post_error_button_action_invalid='Выберите, что делает кнопка.',
    post_error_audience_invalid='Выберите, кому отправить пост.',
    post_error_people_required='Добавьте хотя бы один @username или Telegram ID.',
    post_error_people_unused='Вы указали людей, но выбрали другую аудиторию. Выберите «Конкретные люди» или очистите список.',
    post_error_people_too_many='Это больше 500 человек. Выберите аудиторию.',
    post_error_image_invalid='Не удалось прочитать картинку. Загрузите JPEG, PNG или WebP.',
    post_error_image_too_large='Картинка слишком большая: не больше 5 МБ.',
    post_error_image_shape='Telegram не отправляет картинки, у которых одна сторона больше другой в 20 раз. Обрежьте её и попробуйте снова.',
    post_error_not_draft='Этот пост уже отправлен.', post_error_not_sending='Этот пост сейчас не отправляется.',
    post_error_audience_empty='Некому отправлять: аудитория сейчас пуста.',
    post_error_test_not_found='Нет пользователя бота с таким юзернеймом или ID.',
    post_error_not_found='Этого поста больше нет.', post_error_generic='Не получилось. Попробуйте ещё раз.',
)
assert CATALOGS['en'].keys() == CATALOGS['uz'].keys() == CATALOGS['ru'].keys()

# Files refused at upload, on the tools page: how often, and why.
CATALOGS['en'].update(
    refusals='Files refused at upload',
    refusals_desc='Uploads stopped before any tool could run, by reason. Only the reason is kept, never the file.',
    refusals_since='Counted since', refusals_count='Refused', refusals_share='Of all uploads', refusals_reason='Reason',
    refusals_people='People: {n}', refusals_tried='Uploads tried: {n}',
    refusals_none='No upload was refused in this period',
    refusals_none_desc='A refusal appears here as soon as a file is turned away at upload. Check the environment and channel filters.',
    refused_file_too_large='Larger than the plan’s file size limit', refused_unsupported_file='A file type we don’t take',
    refused_unsupported_type='Not a PDF, image or Office file inside', refused_page_limit='More pages than one task may have',
    refused_password_required='Password-protected; the password was asked for', refused_password_invalid='Wrong password',
    refused_active_content_unsupported='PDF viewer actions, scripts or attachments (even “open at page 1”); Office macros or embedded objects',
    refused_external_content_unsupported='Office file with links or outside content', refused_interactive_pdf_unsupported='PDF with fillable fields',
    refused_signed_pdf_unsupported='Digitally signed PDF', refused_invalid_pdf='Damaged or unreadable PDF',
    refused_invalid_file='Empty or unreadable file', refused_invalid_image='Damaged or unreadable image',
    refused_invalid_archive='Damaged or unreadable Office file', refused_image_pixel_limit='Image too large in pixels',
    refused_page_dimensions_invalid='Page size too large or invalid', refused_conversion_preflight_unavailable='Office conversion was unavailable',
    refused_processor_timeout='Reading the file took too long', refused_processor_failed='Reading the file failed',
)
CATALOGS['uz'].update(
    refusals='Yuklashda rad etilgan fayllar',
    refusals_desc='Hech bir vosita ishga tushmasidan oldin to‘xtatilgan yuklashlar, sababi bo‘yicha. Faqat sabab saqlanadi, fayl emas.',
    refusals_since='Hisob boshlangan sana:', refusals_count='Rad etilgan', refusals_share='Barcha yuklashlardan', refusals_reason='Sabab',
    refusals_people='Odamlar: {n}', refusals_tried='Urinilgan yuklashlar: {n}',
    refusals_none='Bu davrda hech bir yuklash rad etilmadi',
    refusals_none_desc='Fayl yuklashda rad etilishi bilan shu yerda ko‘rinadi. Muhit va kanal filtrlarini tekshiring.',
    refused_file_too_large='Tarifdagi fayl hajmi limitidan katta', refused_unsupported_file='Biz qabul qilmaydigan fayl turi',
    refused_unsupported_type='Ichi PDF, rasm yoki Office fayli emas', refused_page_limit='Bitta vazifaga ruxsat etilganidan ko‘p sahifa',
    refused_password_required='Parol bilan himoyalangan; parol so‘raldi', refused_password_invalid='Parol noto‘g‘ri',
    refused_active_content_unsupported='PDF’da ko‘ruvchi amallari, skriptlar yoki ilovalar (hatto “1-sahifada ochish”); Office’da makros yoki ichki obyektlar',
    refused_external_content_unsupported='Havola yoki tashqi tarkibli Office fayli', refused_interactive_pdf_unsupported='To‘ldiriladigan maydonli PDF',
    refused_signed_pdf_unsupported='Elektron imzoli PDF', refused_invalid_pdf='Buzilgan yoki o‘qib bo‘lmaydigan PDF',
    refused_invalid_file='Bo‘sh yoki o‘qib bo‘lmaydigan fayl', refused_invalid_image='Buzilgan yoki o‘qib bo‘lmaydigan rasm',
    refused_invalid_archive='Buzilgan yoki o‘qib bo‘lmaydigan Office fayli', refused_image_pixel_limit='Rasm piksellari juda ko‘p',
    refused_page_dimensions_invalid='Sahifa o‘lchami juda katta yoki noto‘g‘ri', refused_conversion_preflight_unavailable='Office konvertatsiyasi ishlamayotgan edi',
    refused_processor_timeout='Faylni o‘qish juda uzoq davom etdi', refused_processor_failed='Faylni o‘qib bo‘lmadi',
)
CATALOGS['ru'].update(
    refusals='Файлы, отклонённые при загрузке',
    refusals_desc='Загрузки, остановленные до запуска любого инструмента, по причинам. Хранится только причина, сам файл — нет.',
    refusals_since='Учитываются с', refusals_count='Отклонено', refusals_share='От всех загрузок', refusals_reason='Причина',
    refusals_people='Людей: {n}', refusals_tried='Попыток загрузки: {n}',
    refusals_none='За этот период ни одна загрузка не отклонена',
    refusals_none_desc='Отказ появится здесь, как только файл не примут при загрузке. Проверьте фильтры среды и канала.',
    refused_file_too_large='Больше лимита размера файла по тарифу', refused_unsupported_file='Тип файла, который мы не принимаем',
    refused_unsupported_type='Внутри не PDF, не изображение и не файл Office', refused_page_limit='Больше страниц, чем допускает одна задача',
    refused_password_required='Защищён паролем; пароль запрошен', refused_password_invalid='Неверный пароль',
    refused_active_content_unsupported='В PDF действия просмотрщика, скрипты или вложения (даже «открыть на 1-й странице»); в Office макросы или встроенные объекты',
    refused_external_content_unsupported='Файл Office со ссылками или внешним содержимым', refused_interactive_pdf_unsupported='PDF с заполняемыми полями',
    refused_signed_pdf_unsupported='PDF с электронной подписью', refused_invalid_pdf='Повреждённый или нечитаемый PDF',
    refused_invalid_file='Пустой или нечитаемый файл', refused_invalid_image='Повреждённое или нечитаемое изображение',
    refused_invalid_archive='Повреждённый или нечитаемый файл Office', refused_image_pixel_limit='Слишком много пикселей в изображении',
    refused_page_dimensions_invalid='Размер страницы слишком большой или неверный', refused_conversion_preflight_unavailable='Конвертация Office была недоступна',
    refused_processor_timeout='Чтение файла заняло слишком много времени', refused_processor_failed='Не удалось прочитать файл',
)

# The new editors' switches and budgets (editor_settings.py).
CATALOGS['en'].update(
    editor='Editor', editor_desc='Which parts of the new PDF and slide editors are on, and how much free work each account gets. Takes effect at once, without a deploy.',
    editor_switches='Switches', editor_switches_note='All off by default. To go back to the old editor, turn off the new editor.',
    editor_flag_editor_v2='New editor', editor_flag_pdfcraft='New PDF engine', editor_flag_text_edit='Editing text already in a PDF',
    editor_flag_deck_editor='Slide editor', editor_flag_edit_buttons='Edit buttons under results', editor_flag_count_once='Count one task per draft',
    editor_flag_photos_task='Fetching pictures outside an AI run', editor_flag_vector_blackout='Black out keeps the page’s text (needs the new PDF engine)',
    editor_budgets='Free work per account per day', editor_budgets_note='Seconds of work on the Free plan; paid plans get that many times more.',
    editor_budget_inspect='Reading a file', editor_budget_text_check='Checking black-out pages', editor_budget_preview='Page previews',
    editor_budget_render_deck='Drawing slides', editor_budget_photos='Deck pictures', editor_budget_paid_multiplier='Paid plan multiplier',
)
CATALOGS['uz'].update(
    editor='Muharrir', editor_desc='Yangi PDF va slayd muharrirlarining qaysi qismlari yoqilgani va har bir hisobga qancha bepul ish berilishi. Darhol, deploysiz qo‘llanadi.',
    editor_switches='Kalitlar', editor_switches_note='Hammasi dastlab o‘chirilgan. Eski muharrirga qaytish uchun yangi muharrirni o‘chiring.',
    editor_flag_editor_v2='Yangi muharrir', editor_flag_pdfcraft='Yangi PDF mexanizmi', editor_flag_text_edit='PDF’dagi mavjud matnni tahrirlash',
    editor_flag_deck_editor='Slayd muharriri', editor_flag_edit_buttons='Natijalar ostidagi tahrirlash tugmalari', editor_flag_count_once='Bitta qoralamani bitta vazifa deb hisoblash',
    editor_flag_photos_task='Rasmlarni AI ishidan tashqari olish', editor_flag_vector_blackout='Bo‘yab yopishda sahifa matni saqlanadi (yangi PDF mexanizmi kerak)',
    editor_budgets='Har bir hisobga kuniga bepul ish', editor_budgets_note='Free tarifidagi ish soniyalari; pullik tariflarga shuncha barobar ko‘p beriladi.',
    editor_budget_inspect='Faylni o‘qish', editor_budget_text_check='Bo‘yab yopiladigan sahifalarni tekshirish', editor_budget_preview='Sahifalarni oldindan ko‘rish',
    editor_budget_render_deck='Slaydlarni chizish', editor_budget_photos='Taqdimot rasmlari', editor_budget_paid_multiplier='Pullik tarif ko‘paytmasi',
)
CATALOGS['ru'].update(
    editor='Редактор', editor_desc='Какие части новых редакторов PDF и слайдов включены и сколько бесплатной работы получает каждая учётная запись. Применяется сразу, без развёртывания.',
    editor_switches='Переключатели', editor_switches_note='По умолчанию всё выключено. Чтобы вернуться к старому редактору, выключите новый редактор.',
    editor_flag_editor_v2='Новый редактор', editor_flag_pdfcraft='Новый механизм PDF', editor_flag_text_edit='Правка существующего текста в PDF',
    editor_flag_deck_editor='Редактор слайдов', editor_flag_edit_buttons='Кнопки правки под результатами', editor_flag_count_once='Считать один черновик одной задачей',
    editor_flag_photos_task='Подбор изображений вне запуска ИИ', editor_flag_vector_blackout='Закрашивание сохраняет текст страницы (нужен новый механизм PDF)',
    editor_budgets='Бесплатная работа на учётную запись в день', editor_budgets_note='Секунды работы на тарифе Free; на платных тарифах во столько раз больше.',
    editor_budget_inspect='Чтение файла', editor_budget_text_check='Проверка закрашиваемых страниц', editor_budget_preview='Предпросмотр страниц',
    editor_budget_render_deck='Отрисовка слайдов', editor_budget_photos='Изображения в презентациях', editor_budget_paid_multiplier='Множитель платных тарифов',
)
assert CATALOGS['en'].keys() == CATALOGS['uz'].keys() == CATALOGS['ru'].keys()

# Invitations on the account page: friends counted toward Plus months, and the months given.
CATALOGS['en'].update(
    invites_title='Invitations', invites_counted='Friends counted toward Plus',
    invites_this_month='Counted this month (Tashkent)', invites_pending='Joined, not counted yet',
    invites_before='Counted before invitations earned Plus', invites_next='Next reward',
    invites_next_value='{have} of {step} friends → Plus for {days} days',
    invites_rewards='Plus earned by inviting', invites_step='Step', invites_friends='Friends',
    invites_days='Days', invites_from='From', invites_until='Until', invites_message='Bot message',
    invites_none='No Plus earned by inviting yet.',
    invites_note='Free Plus months are never revenue. To stop a misused reward, assign a plan: it wins over every period.')
CATALOGS['uz'].update(
    invites_title='Takliflar', invites_counted='Plus uchun hisoblangan do‘stlar',
    invites_this_month='Bu oy hisoblangan (Toshkent)', invites_pending='Qo‘shilgan, hali hisoblanmagan',
    invites_before='Takliflar Plus bermasdan oldin hisoblangan', invites_next='Keyingi sovg‘a',
    invites_next_value='{step} tadan {have} ta do‘st → {days} kunlik Plus',
    invites_rewards='Taklif uchun olingan Plus', invites_step='Bosqich', invites_friends='Do‘stlar',
    invites_days='Kun', invites_from='Boshlanishi', invites_until='Tugashi', invites_message='Bot xabari',
    invites_none='Taklif uchun hali Plus olinmagan.',
    invites_note='Bepul Plus oylari daromad emas. Suiiste’mol qilingan sovg‘ani to‘xtatish uchun tarif belgilang: u har qanday muddatdan ustun.')
CATALOGS['ru'].update(
    invites_title='Приглашения', invites_counted='Друзей засчитано для Plus',
    invites_this_month='Засчитано в этом месяце (Ташкент)', invites_pending='Присоединились, ещё не засчитаны',
    invites_before='Засчитано до того, как приглашения давали Plus', invites_next='Следующая награда',
    invites_next_value='{have} из {step} друзей → Plus на {days} дн.',
    invites_rewards='Plus за приглашения', invites_step='Шаг', invites_friends='Друзей',
    invites_days='Дней', invites_from='С', invites_until='До', invites_message='Сообщение в боте',
    invites_none='Plus за приглашения пока не получен.',
    invites_note='Бесплатные месяцы Plus не являются доходом. Чтобы остановить злоупотребление, назначьте тариф: он важнее любого периода.')
assert CATALOGS['en'].keys() == CATALOGS['uz'].keys() == CATALOGS['ru'].keys()

# The AI categories' rollout switch (categories_settings.py).
CATALOGS['en'].update(
    categories='AI categories', categories_desc='The categories customers pick in AI PDF and AI Slides: one switch for them all, and which are open. Takes effect at once, without a deploy.',
    categories_switch='Switch', categories_on='Show the category lists in the bot',
    categories_switch_note='Off by default. While it is off, AI PDF and AI Slides open today’s prompt and nothing else changes. A draft started with a category still finishes after it is turned off.',
    categories_ticks='Categories customers may pick',
    categories_ticks_note='Only a ready category can be ticked. A category shows in the bot when the switch is on and it is ticked; Other is always beside them.',
    categories_service_pdf='AI PDF', categories_service_slides='AI Slides', categories_category='Category', categories_drawn='Drawn as',
    categories_deck='Deck', categories_template='PDF template', categories_gates='Checked before it is ready',
    categories_status_draft='Draft', categories_status_ready='Ready', categories_live='Open in the bot', categories_none='No categories yet.',
)
CATALOGS['uz'].update(
    categories='AI kategoriyalari', categories_desc='Mijoz AI PDF va AI Slides’da tanlaydigan kategoriyalar: hammasi uchun bitta kalit va qaysilari ochiq. Darhol, deploysiz qo‘llanadi.',
    categories_switch='Kalit', categories_on='Botda kategoriyalar ro‘yxatini ko‘rsatish',
    categories_switch_note='Dastlab o‘chirilgan. O‘chiq turganda AI PDF va AI Slides bugungidek ochiladi va boshqa hech narsa o‘zgarmaydi. Kategoriya bilan boshlangan qoralama kalit o‘chirilgandan keyin ham yakunlanadi.',
    categories_ticks='Mijozlar tanlay oladigan kategoriyalar',
    categories_ticks_note='Faqat tayyor kategoriyani belgilash mumkin. Kalit yoqilgan va kategoriya belgilangan bo‘lsa, u botda ko‘rinadi; «Boshqa» doim yonida turadi.',
    categories_service_pdf='AI PDF', categories_service_slides='AI Slides', categories_category='Kategoriya', categories_drawn='Ko‘rinishi',
    categories_deck='Taqdimot', categories_template='PDF shablon', categories_gates='Tayyor bo‘lishidan oldin tekshiriladi',
    categories_status_draft='Qoralama', categories_status_ready='Tayyor', categories_live='Botda ochiq', categories_none='Hali kategoriya yo‘q.',
)
CATALOGS['ru'].update(
    categories='Категории ИИ', categories_desc='Категории, которые клиент выбирает в AI PDF и AI Slides: один переключатель для всех и какие из них открыты. Применяется сразу, без развёртывания.',
    categories_switch='Переключатель', categories_on='Показывать списки категорий в боте',
    categories_switch_note='По умолчанию выключено. Пока выключено, AI PDF и AI Slides открываются как сейчас и больше ничего не меняется. Черновик, начатый с категорией, завершится и после выключения.',
    categories_ticks='Категории, которые могут выбрать клиенты',
    categories_ticks_note='Отметить можно только готовую категорию. Категория видна в боте, когда переключатель включён и она отмечена; «Другое» всегда рядом.',
    categories_service_pdf='AI PDF', categories_service_slides='AI Slides', categories_category='Категория', categories_drawn='Оформление',
    categories_deck='Презентация', categories_template='Шаблон PDF', categories_gates='Проверить до готовности',
    categories_status_draft='Черновик', categories_status_ready='Готова', categories_live='Открыта в боте', categories_none='Категорий пока нет.',
)
assert CATALOGS['en'].keys() == CATALOGS['uz'].keys() == CATALOGS['ru'].keys()

# AI documents by category on the tools page, and the category of an AI request.
CATALOGS['en'].update(
    catreport='AI documents by category',
    catreport_desc='AI PDF and AI Slides documents made with a category the customer picked, beside how often each category was picked. Changes to a document are not counted; documents without a category have no row.',
    catreport_chosen='Picked', catreport_choosers='People who picked', catreport_made='Made', catreport_failure='Failure rate',
    catreport_facts_blanked='Facts left blank', catreport_template_fallback='Plain PDF page',
    catreport_block_fallback='Part drawn plain', catreport_repinned='Slide layout changed',
    catreport_facts_blanked_def='A name, number, date or source the customer did not give was left blank instead of made up.',
    catreport_template_fallback_def='The category’s PDF template could not be drawn, so the plain page was used.',
    catreport_block_fallback_def='One part of the PDF template was drawn in its plain form.',
    catreport_repinned_def='A slide’s planned layout did not fit its text and another one was used.',
    catreport_share_note='The last four columns are shares of each category’s finished documents.',
    catreport_of_all='{n} of {total} AI documents in this period had a category.',
    catreport_unknown='No longer in the catalogue', catreport_none='No category documents in this period',
    catreport_none_desc='Rows appear once the categories are switched on and customers pick them.',
    catreport_export='Export by category', gen_all_categories='All categories',
)
CATALOGS['uz'].update(
    catreport='Kategoriyalar bo‘yicha AI hujjatlar',
    catreport_desc='Mijoz tanlagan kategoriya bilan yaratilgan AI PDF va AI Slides hujjatlari hamda har bir kategoriya necha marta tanlangani. Hujjatga kiritilgan o‘zgarishlar hisoblanmaydi; kategoriyasiz hujjatlar uchun qator yo‘q.',
    catreport_chosen='Tanlandi', catreport_choosers='Tanlaganlar', catreport_made='Yaratildi', catreport_failure='Xatolar ulushi',
    catreport_facts_blanked='Bo‘sh qoldirilgan faktlar', catreport_template_fallback='Oddiy PDF sahifa',
    catreport_block_fallback='Oddiy chizilgan qism', catreport_repinned='Slayd maketi almashtirildi',
    catreport_facts_blanked_def='Mijoz bermagan ism, raqam, sana yoki manba to‘qib chiqarilmadi, bo‘sh qoldirildi.',
    catreport_template_fallback_def='Kategoriyaning PDF shablonini chizib bo‘lmadi, shuning uchun oddiy sahifa ishlatildi.',
    catreport_block_fallback_def='PDF shablonining bir qismi oddiy ko‘rinishda chizildi.',
    catreport_repinned_def='Slaydning rejalangan maketiga matn sig‘madi va boshqasi ishlatildi.',
    catreport_share_note='Oxirgi to‘rt ustun har bir kategoriyaning tayyor hujjatlaridagi ulushdir.',
    catreport_of_all='Bu davrdagi {total} ta AI hujjatdan {n} tasi kategoriya bilan yaratilgan.',
    catreport_unknown='Katalogda endi yo‘q', catreport_none='Bu davrda kategoriya bilan yaratilgan hujjat yo‘q',
    catreport_none_desc='Kategoriyalar yoqilib, mijozlar ularni tanlay boshlaganda qatorlar paydo bo‘ladi.',
    catreport_export='Kategoriyalar bo‘yicha yuklab olish', gen_all_categories='Barcha kategoriyalar',
)
CATALOGS['ru'].update(
    catreport='AI-документы по категориям',
    catreport_desc='Документы AI PDF и AI Slides, созданные с выбранной клиентом категорией, и сколько раз выбирали каждую категорию. Изменения документа не считаются; у документов без категории строки нет.',
    catreport_chosen='Выбрано', catreport_choosers='Выбрали', catreport_made='Создано', catreport_failure='Доля ошибок',
    catreport_facts_blanked='Факты оставлены пустыми', catreport_template_fallback='Простая страница PDF',
    catreport_block_fallback='Часть нарисована просто', catreport_repinned='Макет слайда заменён',
    catreport_facts_blanked_def='Имя, число, дата или источник, которых клиент не дал, оставлены пустыми, а не выдуманы.',
    catreport_template_fallback_def='Шаблон PDF категории не удалось нарисовать, поэтому использована простая страница.',
    catreport_block_fallback_def='Одна часть шаблона PDF нарисована в простом виде.',
    catreport_repinned_def='Текст не поместился в запланированный макет слайда, и использован другой.',
    catreport_share_note='Последние четыре столбца — доли от готовых документов каждой категории.',
    catreport_of_all='{n} из {total} AI-документов за период созданы с категорией.',
    catreport_unknown='Больше нет в каталоге', catreport_none='За этот период документов с категорией нет',
    catreport_none_desc='Строки появятся, когда категории включат и клиенты начнут их выбирать.',
    catreport_export='Экспорт по категориям', gen_all_categories='Все категории',
)
assert CATALOGS['en'].keys() == CATALOGS['uz'].keys() == CATALOGS['ru'].keys()

# A customer's AI documents (user page): counted, never shown, and deleted when the customer asks support.
CATALOGS['en'].update(
    documents_title='AI documents kept for changes',
    documents_desc='Each AI document and the files a change of it needs stay until the customer asks for them to be deleted. Their contents are not shown here.',
    documents_count='{all} AI documents, {kept} of them kept for changes.',
    documents_delete='Delete AI documents',
    documents_delete_desc='Deletes every AI document of this account, with the files kept for changing them: what the customer asks for under the privacy policy. Files already sent stay in their chat. This cannot be undone.',
    documents_delete_confirm='I understand: every AI document of this account is deleted for good.',
)
CATALOGS['uz'].update(
    documents_title='O‘zgartirish uchun saqlanayotgan AI hujjatlar',
    documents_desc='Har bir AI hujjat va uni o‘zgartirish uchun kerakli fayllar mijoz o‘chirishni so‘ramaguncha saqlanadi. Ularning mazmuni bu yerda ko‘rsatilmaydi.',
    documents_count='{all} ta AI hujjat, ulardan {kept} tasi o‘zgartirish uchun saqlanmoqda.',
    documents_delete='AI hujjatlarni o‘chirish',
    documents_delete_desc='Bu hisobning barcha AI hujjatlarini ularni o‘zgartirish uchun saqlangan fayllar bilan birga o‘chiradi: mijoz maxfiylik siyosatiga ko‘ra so‘raydigan amal. Yuborilgan fayllar chatda qoladi. Buni qaytarib bo‘lmaydi.',
    documents_delete_confirm='Tushundim: bu hisobning barcha AI hujjatlari butunlay o‘chiriladi.',
)
CATALOGS['ru'].update(
    documents_title='ИИ-документы, хранящиеся для правок',
    documents_desc='Каждый ИИ-документ и файлы, нужные для его изменения, хранятся, пока клиент не попросит их удалить. Их содержимое здесь не показывается.',
    documents_count='ИИ-документов: {all}, из них хранятся для правок: {kept}.',
    documents_delete='Удалить ИИ-документы',
    documents_delete_desc='Удаляет все ИИ-документы этого аккаунта вместе с файлами, хранящимися для их изменения: то, о чём клиент просит по политике конфиденциальности. Уже отправленные файлы остаются в чате. Отменить нельзя.',
    documents_delete_confirm='Понимаю: все ИИ-документы этого аккаунта будут удалены навсегда.',
)
# Where newcomers came from (the tag on the bot link) and which service people stopped at.
CATALOGS['en'].update(
    came_from='Came from',
    came_from_none='No tag',
    sources_title='Where people came from',
    sources_desc='People who joined in the period, by the tag on the bot link they opened. Documents, return visits and payments are counted up to now.',
    sources_tag='Link tag',
    sources_invite='Invite link',
    sources_other='Other tags',
    sources_opened='Opened the bot',
    sources_made='Got a document',
    sources_back='Came back another day',
    sources_paid='Paid',
    sources_hint='Give every ad or post its own link, with letters, digits, _ or - after start=, such as',
    services_title='Which service people chose',
    services_desc='People who chose a service in the bot in the period, and how many went on with that same service, counted up to now. Only AI services ask for a description.',
    services_chose='Chose',
    services_described='Described',
    services_started='Started',
    services_result='Got a result',
    services_share='Started, of those who chose',
)
CATALOGS['uz'].update(
    came_from='Qayerdan kelgan',
    came_from_none='Belgisiz',
    sources_title='Odamlar qayerdan kelgan',
    sources_desc='Davr ichida qo‘shilganlar, ochgan bot havolasidagi belgi bo‘yicha. Hujjatlar, qaytishlar va to‘lovlar hozirgacha hisoblanadi.',
    sources_tag='Havola belgisi',
    sources_invite='Taklif havolasi',
    sources_other='Boshqa belgilar',
    sources_opened='Botni ochdi',
    sources_made='Hujjat oldi',
    sources_back='Boshqa kuni qaytdi',
    sources_paid='To‘ladi',
    sources_hint='Har bir reklama yoki postga alohida havola bering: start= dan keyin harf, raqam, _ yoki -, masalan',
    services_title='Qaysi xizmat tanlandi',
    services_desc='Davr ichida botda xizmat tanlaganlar va ulardan nechtasi aynan shu xizmatni davom ettirgani, hozirgacha. Tavsifni faqat AI xizmatlari so‘raydi.',
    services_chose='Tanladi',
    services_described='Tasvirladi',
    services_started='Boshladi',
    services_result='Natija oldi',
    services_share='Tanlaganlardan boshlagani',
)
CATALOGS['ru'].update(
    came_from='Откуда пришёл',
    came_from_none='Без метки',
    sources_title='Откуда пришли люди',
    sources_desc='Кто присоединился за период, по метке в ссылке на бота, которую они открыли. Документы, возвраты и оплаты считаются до сегодняшнего дня.',
    sources_tag='Метка ссылки',
    sources_invite='Ссылка-приглашение',
    sources_other='Другие метки',
    sources_opened='Открыли бота',
    sources_made='Получили документ',
    sources_back='Вернулись в другой день',
    sources_paid='Оплатили',
    sources_hint='Дайте каждой рекламе или посту свою ссылку: после start= буквы, цифры, _ или -, например',
    services_title='Какой сервис выбрали',
    services_desc='Кто выбрал сервис в боте за период и сколько из них продолжили с этим же сервисом, до сегодняшнего дня. Описание просят только ИИ-сервисы.',
    services_chose='Выбрали',
    services_described='Описали',
    services_started='Запустили',
    services_result='Получили результат',
    services_share='Запустили из выбравших',
)
assert CATALOGS['en'].keys() == CATALOGS['uz'].keys() == CATALOGS['ru'].keys()
