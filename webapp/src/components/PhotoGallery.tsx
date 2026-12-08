/** Swipeable venue photo gallery, using native scroll snap rather than a carousel library. */

import { useRef, useState } from 'react'
import { mediaUrl } from '../api'

export function PhotoGallery({ photos, alt }: { photos: string[]; alt: string }) {
  const [index, setIndex] = useState(0)
  const trackRef = useRef<HTMLDivElement>(null)

  if (photos.length === 0) {
    // Shorter than a real gallery: an empty 4:3 box wastes most of the screen
    // and pushes venue names below the fold.
    return (
      <div className="flex h-28 items-center justify-center bg-tg-secondary-bg text-4xl">
        🏛️
      </div>
    )
  }

  const onScroll = () => {
    const el = trackRef.current
    if (!el) return
    setIndex(Math.round(el.scrollLeft / el.clientWidth))
  }

  return (
    <div className="relative">
      <div
        ref={trackRef}
        onScroll={onScroll}
        className="flex aspect-[4/3] snap-x snap-mandatory overflow-x-auto scroll-smooth"
        style={{ scrollbarWidth: 'none' }}
      >
        {photos.map((photo, i) => (
          <img
            key={photo}
            src={mediaUrl(photo)}
            alt={`${alt} ${i + 1}`}
            loading={i === 0 ? 'eager' : 'lazy'}
            className="h-full w-full shrink-0 snap-center object-cover"
          />
        ))}
      </div>

      {photos.length > 1 && (
        <div className="absolute bottom-2 left-0 right-0 flex justify-center gap-1.5">
          {photos.map((photo, i) => (
            <span
              key={photo}
              className={`h-1.5 rounded-full transition-all ${
                i === index ? 'w-4 bg-white' : 'w-1.5 bg-white/50'
              }`}
            />
          ))}
        </div>
      )}
    </div>
  )
}
