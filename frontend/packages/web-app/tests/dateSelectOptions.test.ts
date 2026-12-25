import assert from 'node:assert/strict'

import { it } from 'vitest'

import { dateSelectList, getDateSelectOptions } from '../src/components/DataBatch/config.ts'

const translate = (key: string) => `TR:${key}`

const chineseFormatValues = dateSelectList
  .filter(item => /[^\x00-\x7F]/.test(item.value))
  .map(item => item.value)

it('keeps the full date format option list unchanged for Chinese locales', () => {
  for (const locale of ['zh-CN', 'zh']) {
    const result = getDateSelectOptions(dateSelectList, locale, translate)
    assert.deepEqual(result.map(item => item.key), dateSelectList.map(item => item.key))
    assert.deepEqual(result.map(item => item.value), dateSelectList.map(item => item.value))
    assert.equal(result.length, dateSelectList.length)
  }
})

it('excludes date formats containing literal Chinese characters in non-Chinese locales', () => {
  assert.ok(chineseFormatValues.length > 0)

  for (const locale of ['en-US', 'ru-RU']) {
    const result = getDateSelectOptions(dateSelectList, locale, translate)
    assert.equal(result.length, dateSelectList.length - chineseFormatValues.length)

    const values = result.map(item => item.value)
    for (const formatValue of chineseFormatValues)
      assert.ok(!values.includes(formatValue), `unexpected Chinese format ${formatValue} in ${locale}`)

    assert.ok(values.includes('%Y-%m-%d %H:%M:%S'))
    assert.ok(values.includes('%m.%d %H:%M:%S'))
    assert.ok(values.includes('%H:%M'))
    for (const item of result)
      assert.equal(item.label, `TR:dataBacthDateSelectList.${item.key}`)
  }
})

it('preserves relative option order and does not mutate the source list', () => {
  const snapshot = structuredClone(dateSelectList)
  const english = getDateSelectOptions(dateSelectList, 'en-US', translate)
  const expectedKeys = dateSelectList
    .filter(item => !/[^\x00-\x7F]/.test(item.value))
    .map(item => item.key)

  assert.deepEqual(english.map(item => item.key), expectedKeys)
  assert.deepEqual(dateSelectList, snapshot)
})
