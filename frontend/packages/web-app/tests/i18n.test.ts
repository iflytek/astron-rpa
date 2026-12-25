import assert from 'node:assert/strict'

import { afterEach, it } from 'vitest'

import locales from '../src/constants/i18n.ts'
import i18next, { translate } from '../src/plugins/i18next.ts'

afterEach(async () => {
  await i18next.changeLanguage('zh-CN')
})

function flattenValues(value: Record<string, unknown>, prefix = ''): Record<string, unknown> {
  return Object.entries(value).reduce<Record<string, unknown>>((acc, [key, val]) => {
    const path = prefix ? `${prefix}.${key}` : key
    if (val && typeof val === 'object' && !Array.isArray(val))
      return Object.assign(acc, flattenValues(val as Record<string, unknown>, path))
    acc[path] = val
    return acc
  }, {})
}

it('ru-RU locale is registered and supported', () => {
  const ru = locales.find(locale => locale.lng === 'ru-RU')
  assert.equal(ru?.lang, 'Русский')
  assert.ok((i18next.options.supportedLngs as string[]).includes('ru-RU'))
})

it('all registered locales have identical keys to en-US with non-empty translations', () => {
  const enUS = locales.find(locale => locale.lng === 'en-US')?.value as Record<string, unknown>
  const expectedValues = flattenValues(enUS)
  const expectedKeys = Object.keys(expectedValues).sort()
  assert.ok(expectedKeys.length > 0)

  for (const locale of locales) {
    const values = flattenValues(locale.value)
    assert.deepEqual(Object.keys(values).sort(), expectedKeys, `key mismatch in ${locale.lng}`)

    for (const key of expectedKeys) {
      const value = values[key]
      assert.equal(typeof value, 'string', `non-string value at ${key} in ${locale.lng}`)
      assert.ok((value as string).length > 0, `empty value at ${key} in ${locale.lng}`)
    }
  }
})

it('translate falls back to en-US for atom metadata without ru-RU labels', async () => {
  await i18next.changeLanguage('ru-RU')
  assert.equal(i18next.language, 'ru-RU')

  assert.equal(translate({ 'zh-CN': '打开文件', 'en-US': 'Open file' }), 'Open file')
  assert.equal(translate({ 'zh-CN': 'Открыть', 'en-US': 'Open', 'ru-RU': 'Открыть файл' }), 'Открыть файл')
  assert.equal(translate({ 'zh-CN': 'Открыть {{name}}', 'en-US': 'Open {{name}}', 'ru-RU': 'Открыть {{name}}' }, { name: 'отчёт' }), 'Открыть отчёт')
  assert.equal(translate('Plain string'), 'Plain string')
})

it('i18next falls back to en-US instead of zh-CN for missing keys in non-Chinese locales', async () => {
  await i18next.changeLanguage('ru-RU')
  i18next.addResources('en-US', 'translation', { testEnFallbackOnly: 'English fallback text' })
  try {
    assert.equal(i18next.t('testEnFallbackOnly'), 'English fallback text')
  }
  finally {
    i18next.removeResourceBundle('en-US', 'translation')
    i18next.addResourceBundle('en-US', 'translation', locales.find(l => l.lng === 'en-US')?.value)
  }
})
