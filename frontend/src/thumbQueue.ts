/**
 * Thumbnail mounting queue.
 *
 * The strip is preloaded in full: as soon as the panel opens every page is
 * queued, so scrolling never waits for a render and scrolling back up never
 * re-renders anything. Rendering all of them at once would still stall the main
 * thread hard enough to judder, so the queue releases a few mounts per frame —
 * the work happens in the background, before the reader gets there.
 */

const MOUNTS_PER_FRAME = 3

const waiting: (() => void)[] = []
let frameScheduled = false

function drain() {
  frameScheduled = false
  waiting.splice(0, MOUNTS_PER_FRAME).forEach((release) => release())
  if (waiting.length > 0) schedule()
}

function schedule() {
  if (frameScheduled) return
  frameScheduled = true
  if (typeof window.requestAnimationFrame === 'function') {
    window.requestAnimationFrame(drain)
    return
  }
  window.setTimeout(drain, 16)
}

/** Resolves on a later frame, a few thumbnails at a time. */
export function scheduleThumbnailMount(): Promise<void> {
  return new Promise((resolve) => {
    waiting.push(resolve)
    schedule()
  })
}
