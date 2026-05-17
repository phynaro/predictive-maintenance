import React, { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { DayPicker } from 'react-day-picker'
import { format, setHours, setMinutes } from 'date-fns'
import { fromDatetimeLocalValue, toDatetimeLocalValue } from '../utils/datetimeLocal'
import 'react-day-picker/style.css'
import '../styles/pulse-datepicker.css'

interface DateTimeFieldProps {
  label: string
  value: string
  onChange: (value: string) => void
  max?: string
  min?: string
}

function clampDate(date: Date, min?: Date, max?: Date): Date {
  let next = date
  if (min && next < min) next = min
  if (max && next > max) next = max
  return next
}

function mergeDayAndTime(day: Date, timeSource: Date): Date {
  return setMinutes(setHours(day, timeSource.getHours()), timeSource.getMinutes())
}

export const DateTimeField: React.FC<DateTimeFieldProps> = ({
  label,
  value,
  onChange,
  max,
  min,
}) => {
  const id = useId()
  const rootRef = useRef<HTMLDivElement>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const popoverRef = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState(false)
  const [popoverPos, setPopoverPos] = useState({ top: 0, left: 0 })

  const selected = fromDatetimeLocalValue(value)
  const minDate = min ? fromDatetimeLocalValue(min) : undefined
  const maxDate = max ? fromDatetimeLocalValue(max) : undefined

  const commit = useCallback(
    (next: Date) => {
      const clamped = clampDate(next, minDate, maxDate)
      onChange(toDatetimeLocalValue(clamped))
    },
    [minDate, maxDate, onChange],
  )

  const updatePopoverPosition = useCallback(() => {
    const trigger = triggerRef.current
    if (!trigger) return
    const rect = trigger.getBoundingClientRect()
    const popoverWidth = 280
    const margin = 8
    let left = rect.left
    if (left + popoverWidth > window.innerWidth - margin) {
      left = window.innerWidth - popoverWidth - margin
    }
    setPopoverPos({
      top: rect.bottom + 6,
      left: Math.max(margin, left),
    })
  }, [])

  useLayoutEffect(() => {
    if (!open) return
    updatePopoverPosition()
    window.addEventListener('resize', updatePopoverPosition)
    window.addEventListener('scroll', updatePopoverPosition, true)
    return () => {
      window.removeEventListener('resize', updatePopoverPosition)
      window.removeEventListener('scroll', updatePopoverPosition, true)
    }
  }, [open, updatePopoverPosition])

  useEffect(() => {
    if (!open) return
    const onPointerDown = (e: MouseEvent) => {
      const target = e.target as Node
      if (rootRef.current?.contains(target) || popoverRef.current?.contains(target)) return
      setOpen(false)
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('mousedown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  const onDaySelect = (day: Date | undefined) => {
    if (!day) return
    commit(mergeDayAndTime(day, selected))
  }

  const onTimeChange = (hours: number, minutes: number) => {
    const h = Math.min(23, Math.max(0, hours))
    const m = Math.min(59, Math.max(0, minutes))
    commit(setMinutes(setHours(selected, h), m))
  }

  const disabledMatchers = [
    ...(minDate ? [{ before: minDate }] : []),
    ...(maxDate ? [{ after: maxDate }] : []),
  ]

  const popover = open ? (
    <div
      ref={popoverRef}
      className="pulse-datetime__popover pulse-datetime__popover--portal"
      role="dialog"
      aria-label={`${label} date and time`}
      style={{ position: 'fixed', top: popoverPos.top, left: popoverPos.left, zIndex: 1000 }}
    >
      <DayPicker
        mode="single"
        selected={selected}
        onSelect={onDaySelect}
        disabled={disabledMatchers.length ? disabledMatchers : undefined}
        showOutsideDays
        className="pulse-rdp"
        defaultMonth={selected}
      />

      <div className="pulse-datetime__time">
        <span className="pulse-datetime__time-label">Time</span>
        <div className="pulse-datetime__time-inputs">
          <input
            type="number"
            className="pulse-datetime__time-input"
            min={0}
            max={23}
            value={selected.getHours()}
            aria-label="Hours"
            onChange={(e) => onTimeChange(Number(e.target.value), selected.getMinutes())}
          />
          <span className="pulse-datetime__time-sep">:</span>
          <input
            type="number"
            className="pulse-datetime__time-input"
            min={0}
            max={59}
            value={selected.getMinutes()}
            aria-label="Minutes"
            onChange={(e) => onTimeChange(selected.getHours(), Number(e.target.value))}
          />
        </div>
      </div>
    </div>
  ) : null

  return (
    <div className="pulse-datetime" ref={rootRef}>
      <span className="pulse-datetime__label" id={`${id}-label`}>
        {label}
      </span>
      <button
        ref={triggerRef}
        type="button"
        className={`pulse-datetime__trigger${open ? ' pulse-datetime__trigger--open' : ''}`}
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-labelledby={`${id}-label`}
        onClick={() => setOpen((o) => !o)}
      >
        <span className="pulse-datetime__trigger-date">{format(selected, 'MMM d, yyyy')}</span>
        <span className="pulse-datetime__trigger-time">{format(selected, 'HH:mm')}</span>
        <span className="pulse-datetime__chevron" aria-hidden>
          ▾
        </span>
      </button>

      {popover && createPortal(popover, document.body)}
    </div>
  )
}
