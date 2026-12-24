import { ref, watchEffect } from 'vue'

const en = {
  documents: 'Documents', metrics: 'Metrics', logout: 'Log out', login: 'Log in',
  email: 'Email', password: 'Password', loginHint: 'Demo access is already filled in.',
  upload: 'Upload files', drop: 'or drop PDF, JPEG or PNG files anywhere on this page', dropNow: 'Drop the files to upload them',
  tryDemo: 'Send a demo document', choose: 'Choose a document', uploading: 'Uploading…', exists: '{n}: this file was already uploaded',
  search: 'Search supplier, number or file name', all: 'All', loading: 'Loading…', empty: 'No documents here.',
  file: 'File', received: 'Received', status: 'Status', prev: 'Previous', next: 'Next', page: 'Page {n} of {m}',
  exportInvoices: 'Export invoices (CSV)', exportItems: 'Export rows (CSV)',
  back: 'All documents', pageAlt: 'Page {n} of the document', noPages: 'The file cannot be shown.',
  processing: 'The document is being processed. This page updates itself.',
  approve: 'Approve', approveAnyway: 'Approve anyway', save: 'Save and check', reject: 'Reject', again: 'Process again', nextDocument: 'Next document',
  hasWarnings: 'Some checks have failed. Correct the values, or approve the document as it is.',
  requiredMissing: 'Fill in supplier, number, date, currency and total to approve.',
  allGood: 'All checks passed. Compare the values with the document and approve.', lowOnly: 'The sums are correct, but some values were hard to read. They are marked below.',
  items: 'Rows', addRow: 'Add a row', removeRow: 'Remove row {n}', history: 'History', changedTo: '{n}: {from} → {to}', nothing: 'empty', rowsCount: 'rows', rowField: 'Row {n}, {field}',
  notFound: 'Not found in the document', lowConfidence: 'Hard to read: {n}% confidence', required: 'Required', invalid: 'Check this value', edited: 'Corrected by hand',
  readBy: 'Read by: {n}', time: '{n} s', viaOcr: 'photo or scan', viaText: 'PDF with text',
  network: 'No connection to the server.', failed: 'Something went wrong. Try again.', conflict: 'Somebody has already changed this document. The current version is shown.',
  closed: 'This document is already closed.', file_too_large: 'The file is larger than 15 MB.', file_type: 'Only PDF, JPEG and PNG files are supported.',
  demo_upload: 'The browser demo cannot read new files. Choose a document from the list of samples.',
  wrong_credentials: 'Wrong email or password.', missing_fields: 'Fill in supplier, number, date, currency and total to approve.', checks_failed: 'Some checks have failed.', not_found: 'The document does not exist.', invalidFields: 'Some values are written incorrectly. They are marked below.',
  'status.queued': 'Processing', 'status.needs_review': 'Needs review', 'status.ready': 'Ready to approve', 'status.approved': 'Approved', 'status.rejected': 'Rejected',
  'source.upload': 'Uploaded', 'source.email': 'Email', 'source.sample': 'Demo',
  'field.document_type': 'Type', 'field.supplier_name': 'Supplier', 'field.supplier_tax_id': 'Tax ID', 'field.number': 'Number', 'field.issue_date': 'Date', 'field.currency': 'Currency',
  'field.subtotal': 'Without VAT', 'field.vat_amount': 'VAT', 'field.total': 'Total', 'field.items': 'Rows',
  'field.description': 'Description', 'field.quantity': 'Quantity', 'field.unit_price': 'Price', 'field.amount': 'Amount',
  'type.invoice': 'Invoice', 'type.act': 'Act of completed work',
  'check.missing': '{field}: no value', 'check.date': 'The date is in the future or too old', 'check.row': 'Row {row}: quantity × price is {expected}, but {printed} is printed',
  'check.no_items': 'No rows were found', 'check.rows_sum': 'The rows add up to {expected}, but {printed} is printed', 'check.total': 'The total should be {expected}, but {printed} is printed',
  'check.vat': 'VAT is larger than the total', 'check.duplicate': 'The same invoice already exists: document {document}',
  'event.received': 'Received', 'event.processed': 'Processed', 'event.corrected': 'Corrected', 'event.approved': 'Approved', 'event.rejected': 'Rejected', 'event.requeued': 'Sent to processing again', 'event.exported': 'Added to Google Sheets',
  metricsTitle: 'How well it works', straight: 'Processed without review', straightOf: '{n} of {m} documents', speedPdf: 'PDF, typical time', speedPhoto: 'Photo, typical time', waiting: 'Waiting for a person',
  accuracyTitle: 'Values that people left unchanged', accuracyText: 'Counted on {n} approved documents. Corrections of the supplier’s own mistakes also count as changes.', noApproved: 'Approve the first document to see the accuracy.', noData: 'no data',
}

export type Key = keyof typeof en

const uk: Record<Key, string> = {
  documents: 'Документи', metrics: 'Показники', logout: 'Вийти', login: 'Увійти',
  email: 'Email', password: 'Пароль', loginHint: 'Демо-доступ уже заповнено.',
  upload: 'Завантажити файли', drop: 'або перетягніть PDF, JPEG чи PNG у будь-яке місце сторінки', dropNow: 'Відпустіть файли, щоб завантажити',
  tryDemo: 'Надіслати демо-документ', choose: 'Оберіть документ', uploading: 'Завантаження…', exists: '{n}: цей файл уже завантажено',
  search: 'Пошук за постачальником, номером або назвою файлу', all: 'Усі', loading: 'Завантаження…', empty: 'Тут немає документів.',
  file: 'Файл', received: 'Отримано', status: 'Статус', prev: 'Назад', next: 'Далі', page: 'Сторінка {n} з {m}',
  exportInvoices: 'Експорт рахунків (CSV)', exportItems: 'Експорт позицій (CSV)',
  back: 'Усі документи', pageAlt: 'Сторінка {n} документа', noPages: 'Файл неможливо показати.',
  processing: 'Документ обробляється. Сторінка оновиться сама.',
  approve: 'Підтвердити', approveAnyway: 'Усе одно підтвердити', save: 'Зберегти й перевірити', reject: 'Відхилити', again: 'Обробити ще раз', nextDocument: 'Наступний документ',
  hasWarnings: 'Деякі перевірки не пройдено. Виправте значення або підтвердьте документ як є.',
  requiredMissing: 'Для підтвердження заповніть постачальника, номер, дату, валюту й суму.',
  allGood: 'Усі перевірки пройдено. Порівняйте значення з документом і підтвердьте.', lowOnly: 'Суми сходяться, але деякі значення важко прочитати. Їх позначено нижче.',
  items: 'Позиції', addRow: 'Додати рядок', removeRow: 'Видалити рядок {n}', history: 'Історія', changedTo: '{n}: {from} → {to}', nothing: 'порожньо', rowsCount: 'рядків', rowField: 'Рядок {n}, {field}',
  notFound: 'Не знайдено в документі', lowConfidence: 'Важко прочитати: впевненість {n}%', required: 'Обов’язкове поле', invalid: 'Перевірте це значення', edited: 'Виправлено вручну',
  readBy: 'Прочитав: {n}', time: '{n} с', viaOcr: 'фото або скан', viaText: 'PDF із текстом',
  network: 'Немає зв’язку із сервером.', failed: 'Щось пішло не так. Спробуйте ще раз.', conflict: 'Хтось уже змінив цей документ. Показано актуальну версію.',
  closed: 'Цей документ уже закрито.', file_too_large: 'Файл більший за 15 МБ.', file_type: 'Підтримуються лише файли PDF, JPEG і PNG.',
  demo_upload: 'Демо в браузері не читає нових файлів. Оберіть документ зі списку прикладів.',
  wrong_credentials: 'Неправильний email або пароль.', missing_fields: 'Для підтвердження заповніть постачальника, номер, дату, валюту й суму.', checks_failed: 'Деякі перевірки не пройдено.', not_found: 'Такого документа немає.', invalidFields: 'Деякі значення записано неправильно. Їх позначено нижче.',
  'status.queued': 'Обробляється', 'status.needs_review': 'На перевірці', 'status.ready': 'Готово до підтвердження', 'status.approved': 'Підтверджено', 'status.rejected': 'Відхилено',
  'source.upload': 'Завантажено', 'source.email': 'Email', 'source.sample': 'Демо',
  'field.document_type': 'Тип', 'field.supplier_name': 'Постачальник', 'field.supplier_tax_id': 'Податковий номер', 'field.number': 'Номер', 'field.issue_date': 'Дата', 'field.currency': 'Валюта',
  'field.subtotal': 'Без ПДВ', 'field.vat_amount': 'ПДВ', 'field.total': 'Разом', 'field.items': 'Позиції',
  'field.description': 'Найменування', 'field.quantity': 'Кількість', 'field.unit_price': 'Ціна', 'field.amount': 'Сума',
  'type.invoice': 'Рахунок', 'type.act': 'Акт наданих послуг',
  'check.missing': '{field}: немає значення', 'check.date': 'Дата в майбутньому або надто давня', 'check.row': 'Рядок {row}: кількість × ціна = {expected}, а надруковано {printed}',
  'check.no_items': 'Позицій не знайдено', 'check.rows_sum': 'Сума рядків {expected}, а надруковано {printed}', 'check.total': 'Разом має бути {expected}, а надруковано {printed}',
  'check.vat': 'ПДВ більший за загальну суму', 'check.duplicate': 'Такий рахунок уже є: документ {document}',
  'event.received': 'Отримано', 'event.processed': 'Оброблено', 'event.corrected': 'Виправлено', 'event.approved': 'Підтверджено', 'event.rejected': 'Відхилено', 'event.requeued': 'Надіслано на повторну обробку', 'event.exported': 'Додано в Google Sheets',
  metricsTitle: 'Наскільки добре це працює', straight: 'Оброблено без перевірки', straightOf: '{n} з {m} документів', speedPdf: 'PDF, типовий час', speedPhoto: 'Фото, типовий час', waiting: 'Чекають на людину',
  accuracyTitle: 'Значення, які люди не змінювали', accuracyText: 'Пораховано за підтвердженими документами: {n}. Виправлення помилок самого постачальника теж вважаються змінами.', noApproved: 'Підтвердьте перший документ, щоб побачити точність.', noData: 'немає даних',
}

const dictionaries = { en, uk }
export type Locale = keyof typeof dictionaries

const saved = localStorage.getItem('locale')
export const locale = ref<Locale>(
  saved === 'uk' || saved === 'en' ? saved : navigator.language.startsWith('uk') ? 'uk' : 'en',
)

watchEffect(() => {
  localStorage.setItem('locale', locale.value)
  document.documentElement.lang = locale.value
})

export function t(key: Key, values: Record<string, string | number> = {}): string {
  return dictionaries[locale.value][key].replace(/\{(\w+)\}/g, (_, name: string) => String(values[name] ?? ''))
}

/** Text for an error code from the API. Unknown codes get a general message. */
export function errorText(error: unknown): string {
  const code = error instanceof Error ? error.message : ''
  if (code === 'invalid') return t('invalidFields')
  return code in en ? t(code as Key) : t('failed')
}
