import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { Utils } from '../common/utils'
import { handle, rememberHover } from '../content/contentInject'
import { getElementsByXpath } from '../content/element'
import { notifyHoveredFrame } from '../content/message'

vi.mock('../content/iframe', () => ({
  currentFrameInfo: { iframeTransform: { scaleX: 1, scaleY: 1 } },
  loadIframe: vi.fn(),
  tagFrames: vi.fn(),
}))

vi.mock('../content/message', () => ({
  keepServiceWorkerAlive: vi.fn(),
  notifyContentLoaded: vi.fn(),
  notifyHoveredFrame: vi.fn().mockResolvedValue(true),
}))

describe('on-demand hover description', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.mocked(notifyHoveredFrame).mockClear()
    document.body.innerHTML = '<section><button>A</button><button>B</button></section>'
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('does no hit testing or XPath evaluation from passive pointer movement', () => {
    const hitTest = vi.spyOn(document, 'elementFromPoint')
    const evaluate = vi.spyOn(document, 'evaluate')
    const target = document.querySelector('button')
    rememberHover(new MouseEvent('mousemove', { clientX: 3, clientY: 4 }), target)
    rememberHover(new MouseEvent('mousemove', { clientX: 5, clientY: 6 }), target)

    vi.advanceTimersByTime(6000)

    expect(notifyHoveredFrame).toHaveBeenCalledTimes(1)
    expect(hitTest).not.toHaveBeenCalled()
    expect(evaluate).not.toHaveBeenCalled()
  })

  it('describes the requested element with a positional XPath and no XPath probing', async () => {
    const target = document.querySelectorAll('button')[1]
    const hitTest = vi.spyOn(document, 'elementFromPoint').mockReturnValue(target)
    const evaluate = vi.spyOn(document, 'evaluate')
    rememberHover(new MouseEvent('mousemove', { clientX: 23, clientY: 27 }), target)

    const result = await handle({ key: 'captureHoveredElement', data: {} })

    expect(hitTest).toHaveBeenCalledWith(23, 27)
    expect(evaluate).not.toHaveBeenCalled()
    expect(result.code).toBe('0000')
    expect(getElementsByXpath(Utils.generateXPath(result.data.pathDirs))).toEqual([target])
  })
})
