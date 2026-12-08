import { useEffect, useRef } from 'react'
import { useNavigate } from 'react-router-dom'
import { webApp } from './telegram'

/**
 * Drive Telegram's MainButton for the current screen.
 *
 * The callback is held in a ref so changing it does not detach/reattach the
 * handler on every render — otherwise a click during re-render can be lost.
 */
export function useMainButton(options: {
  text: string
  onClick: () => void
  visible?: boolean
  enabled?: boolean
  loading?: boolean
}): void {
  const { text, onClick, visible = true, enabled = true, loading = false } = options
  const handlerRef = useRef(onClick)
  handlerRef.current = onClick

  useEffect(() => {
    const button = webApp()?.MainButton
    if (!button) return

    const fire = () => handlerRef.current()
    button.onClick(fire)
    return () => {
      button.offClick(fire)
      button.hide()
    }
  }, [])

  useEffect(() => {
    const button = webApp()?.MainButton
    if (!button) return

    button.setText(text)
    if (visible) button.show()
    else button.hide()
    if (enabled && !loading) button.enable()
    else button.disable()
    if (loading) button.showProgress(false)
    else button.hideProgress()
  }, [text, visible, enabled, loading])
}

/** Show Telegram's BackButton and route it, falling back to history. */
export function useBackButton(onBack?: () => void): void {
  const navigate = useNavigate()
  const handlerRef = useRef<() => void>(() => navigate(-1))
  handlerRef.current = onBack ?? (() => navigate(-1))

  useEffect(() => {
    const button = webApp()?.BackButton
    if (!button) return

    const fire = () => handlerRef.current()
    button.onClick(fire)
    button.show()
    return () => {
      button.offClick(fire)
      button.hide()
    }
  }, [])
}

/** Whether a MainButton exists — screens render an in-page button if not. */
export const hasMainButton = (): boolean => Boolean(webApp()?.MainButton)
