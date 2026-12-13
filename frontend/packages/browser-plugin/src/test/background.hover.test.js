import { beforeEach, describe, expect, it, vi } from 'vitest'

import { bgHandler, contentMessageHandler } from '../background/backgroundInject'
import { getIframeElement } from '../background/iframe'
import { Tabs } from '../background/tab'

vi.mock('../background/iframe', async (importOriginal) => ({
  ...await importOriginal(),
  getIframeElement: vi.fn(),
}))

const active = { id: 17, title: 'Picker test', url: 'https://example.test/', active: true }
let time = 0

function announce(frameId, hoveredAt = ++time) {
  const respond = vi.fn()
  contentMessageHandler({ type: 'hoveredFrame', hoveredAt }, { tab: active, frameId }, respond)
  expect(respond).toHaveBeenCalledWith(true)
}

describe('picker hover routing', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    vi.mocked(getIframeElement).mockReset()
    vi.spyOn(Tabs, 'get').mockResolvedValue(active)
    vi.spyOn(Tabs, 'sendTabFrameMessage').mockResolvedValue({ code: '0000', data: { xpath: '//button' } })
  })

  it('asks for a selector only when the desktop requests the hovered element', async () => {
    announce(0)
    expect(Tabs.sendTabFrameMessage).not.toHaveBeenCalled()

    const result = await bgHandler({ key: 'getElement', data: { x: 4, y: 9 } })

    expect(Tabs.sendTabFrameMessage).toHaveBeenCalledTimes(1)
    expect(Tabs.sendTabFrameMessage).toHaveBeenCalledWith(active.id, { key: 'captureHoveredElement', data: {} }, 0)
    expect(result).toMatchObject({ code: '0000', data: { xpath: '//button', tabId: active.id, frameId: 0, isFrame: false } })
  })

  it('keeps the latest frame and converts zero coordinates for iframe picks', async () => {
    announce(3)
    announce(0, time - 1)
    vi.mocked(getIframeElement).mockImplementation(async (_point, element) => element)

    const result = await bgHandler({ key: 'getElement', data: { x: 0, y: 9 } })

    expect(Tabs.sendTabFrameMessage).toHaveBeenCalledTimes(1)
    expect(Tabs.sendTabFrameMessage).toHaveBeenCalledWith(active.id, expect.anything(), 3)
    expect(getIframeElement).toHaveBeenCalledWith({ x: 0, y: 9 }, expect.objectContaining({ frameId: 3, isFrame: true }))
    expect(result.data).toMatchObject({ frameId: 3 })
  })

  it('returns no element when the last hovered tab is no longer active', async () => {
    announce(0)
    vi.mocked(Tabs.get).mockResolvedValue({ ...active, active: false })

    const result = await bgHandler({ key: 'getElement', data: {} })

    expect(result).toMatchObject({ code: '0000', data: null })
    expect(Tabs.sendTabFrameMessage).not.toHaveBeenCalled()
  })

  it('handles a frame that disappeared before the explicit capture request', async () => {
    announce(3)
    vi.mocked(Tabs.sendTabFrameMessage).mockRejectedValue(new Error('Frame removed'))

    const result = await bgHandler({ key: 'getElement', data: {} })

    expect(result).toMatchObject({ code: '0000', data: null })
  })
})
