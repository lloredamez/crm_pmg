'use client';

import React, { useState, useRef, useEffect, useMemo, useCallback } from 'react';
import { createPortal } from 'react-dom';
import { Calendar as CalendarIcon, ChevronLeft, ChevronRight, X } from 'lucide-react';

export interface DateRangeValue {
  startDate: string | null; // YYYY-MM-DD
  endDate: string | null;   // YYYY-MM-DD
  presetLabel?: string;
}

interface DateRangePickerProps {
  value: DateRangeValue;
  onChange: (value: DateRangeValue) => void;
}

const WEEKDAYS = ['Dom', 'Seg', 'Ter', 'Qua', 'Qui', 'Sex', 'Sáb'];
const MONTHS_PT = [
  'Janeiro',
  'Fevereiro',
  'Março',
  'Abril',
  'Maio',
  'Junho',
  'Julho',
  'Agosto',
  'Setembro',
  'Outubro',
  'Novembro',
  'Dezembro',
];

function toIsoDate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

function formatBrDate(iso: string): string {
  const [y, m, d] = iso.split('-');
  if (!y || !m || !d) return iso;
  return `${d}/${m}/${y}`;
}

function addDays(d: Date, days: number): Date {
  const copy = new Date(d.getFullYear(), d.getMonth(), d.getDate());
  copy.setDate(copy.getDate() + days);
  return copy;
}

export const DateRangePicker: React.FC<DateRangePickerProps> = ({ value, onChange }) => {
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const popoverRef = useRef<HTMLDivElement>(null);
  const [popoverCoords, setPopoverCoords] = useState<{ top: number; left: number }>({
    top: 0,
    left: 0,
  });

  const updatePopoverPosition = useCallback(() => {
    if (!containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    const popoverWidth = window.innerWidth >= 640 ? 490 : 320;
    const popoverHeight = 360;
    const margin = 8;

    let left = rect.right - popoverWidth;
    if (left < margin) {
      left = Math.max(margin, rect.left);
    }
    if (left + popoverWidth > window.innerWidth - margin) {
      left = Math.max(margin, window.innerWidth - popoverWidth - margin);
    }

    let top = rect.bottom + margin;
    if (top + popoverHeight > window.innerHeight - margin && rect.top - popoverHeight - margin > margin) {
      top = rect.top - popoverHeight - margin;
    }

    setPopoverCoords({ top, left });
  }, []);

  const now = useMemo(() => new Date(), []);
  const [viewYear, setViewYear] = useState(now.getFullYear());
  const [viewMonth, setViewMonth] = useState(now.getMonth());

  const [draftStart, setDraftStart] = useState<string | null>(value.startDate);
  const [draftEnd, setDraftEnd] = useState<string | null>(value.endDate);
  const [hoverDate, setHoverDate] = useState<string | null>(null);

  useEffect(() => {
    setDraftStart(value.startDate);
    setDraftEnd(value.endDate);
  }, [value.startDate, value.endDate]);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      const target = e.target as Node;
      const inTrigger = containerRef.current && containerRef.current.contains(target);
      const inPopover = popoverRef.current && popoverRef.current.contains(target);
      if (!inTrigger && !inPopover) {
        setOpen(false);
      }
    };
    if (open) {
      updatePopoverPosition();
      document.addEventListener('mousedown', handleClickOutside);
      window.addEventListener('resize', updatePopoverPosition);
      window.addEventListener('scroll', updatePopoverPosition, true);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
      window.removeEventListener('resize', updatePopoverPosition);
      window.removeEventListener('scroll', updatePopoverPosition, true);
    };
  }, [open, updatePopoverPosition]);

  const calendarDays = useMemo(() => {
    const firstDayOfMonth = new Date(viewYear, viewMonth, 1);
    const startWeekday = firstDayOfMonth.getDay();
    const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();

    const cells: Array<{ iso: string; day: number; inMonth: boolean }> = [];

    // Leading days from previous month
    const prevMonthLastDay = new Date(viewYear, viewMonth, 0).getDate();
    for (let i = startWeekday - 1; i >= 0; i--) {
      const d = new Date(viewYear, viewMonth - 1, prevMonthLastDay - i);
      cells.push({ iso: toIsoDate(d), day: d.getDate(), inMonth: false });
    }

    // Current month days
    for (let day = 1; day <= daysInMonth; day++) {
      const d = new Date(viewYear, viewMonth, day);
      cells.push({ iso: toIsoDate(d), day, inMonth: true });
    }

    // Trailing days to complete 42 cells (6 rows)
    const remaining = 42 - cells.length;
    for (let i = 1; i <= remaining; i++) {
      const d = new Date(viewYear, viewMonth + 1, i);
      cells.push({ iso: toIsoDate(d), day: d.getDate(), inMonth: false });
    }

    return cells;
  }, [viewYear, viewMonth]);

  const handleDayClick = (iso: string) => {
    if (!draftStart || (draftStart && draftEnd)) {
      setDraftStart(iso);
      setDraftEnd(null);
    } else {
      if (iso < draftStart) {
        setDraftEnd(draftStart);
        setDraftStart(iso);
      } else {
        setDraftEnd(iso);
      }
    }
  };

  const handlePrevMonth = () => {
    if (viewMonth === 0) {
      setViewMonth(11);
      setViewYear((y) => y - 1);
    } else {
      setViewMonth((m) => m - 1);
    }
  };

  const handleNextMonth = () => {
    if (viewMonth === 11) {
      setViewMonth(0);
      setViewYear((y) => y + 1);
    } else {
      setViewMonth((m) => m + 1);
    }
  };

  const applyPreset = (
    start: Date | null,
    end: Date | null,
    presetLabel: string
  ) => {
    const startIso = start ? toIsoDate(start) : null;
    const endIso = end ? toIsoDate(end) : null;
    setDraftStart(startIso);
    setDraftEnd(endIso);
    if (end) {
      setViewYear(end.getFullYear());
      setViewMonth(end.getMonth());
    }
    onChange({ startDate: startIso, endDate: endIso, presetLabel });
    setOpen(false);
  };

  const handleApply = () => {
    const start = draftStart;
    const end = draftEnd || draftStart;
    onChange({ startDate: start, endDate: end });
    setOpen(false);
  };

  const handleClear = () => {
    setDraftStart(null);
    setDraftEnd(null);
    onChange({ startDate: null, endDate: null, presetLabel: 'Todo o período' });
    setOpen(false);
  };

  const todayIso = toIsoDate(now);
  const effectiveEnd = draftEnd || (draftStart && hoverDate && hoverDate >= draftStart ? hoverDate : null);

  const buttonLabel = useMemo(() => {
    if (value.presetLabel && value.presetLabel !== 'Custom') {
      if (!value.startDate && !value.endDate) return value.presetLabel;
      if (value.startDate) {
        return `${value.presetLabel} (${formatBrDate(value.startDate)} – ${formatBrDate(value.endDate || value.startDate)})`;
      }
    }
    if (value.startDate && value.endDate) {
      if (value.startDate === value.endDate) {
        return formatBrDate(value.startDate);
      }
      return `${formatBrDate(value.startDate)} – ${formatBrDate(value.endDate)}`;
    }
    if (value.startDate) {
      return `A partir de ${formatBrDate(value.startDate)}`;
    }
    return 'Todo o período';
  }, [value]);

  const presets = [
    {
      label: 'Hoje',
      action: () => applyPreset(now, now, 'Hoje'),
    },
    {
      label: 'Últimos 7 dias',
      action: () => applyPreset(addDays(now, -6), now, 'Últimos 7 dias'),
    },
    {
      label: 'Últimos 30 dias',
      action: () => applyPreset(addDays(now, -29), now, 'Últimos 30 dias'),
    },
    {
      label: 'Este mês',
      action: () =>
        applyPreset(
          new Date(now.getFullYear(), now.getMonth(), 1),
          now,
          'Este mês'
        ),
    },
    {
      label: 'Mês passado',
      action: () =>
        applyPreset(
          new Date(now.getFullYear(), now.getMonth() - 1, 1),
          new Date(now.getFullYear(), now.getMonth(), 0),
          'Mês passado'
        ),
    },
    {
      label: 'Todo o período',
      action: () => applyPreset(null, null, 'Todo o período'),
    },
  ];

  return (
    <div className="relative" ref={containerRef}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-2 bg-white hover:bg-slate-50 border border-slate-200 rounded-xl px-3.5 py-2 text-xs font-semibold text-slate-700 shadow-sm transition-colors"
      >
        <CalendarIcon className="w-4 h-4 text-brand-600 shrink-0" />
        <span className="truncate max-w-[260px]">{buttonLabel}</span>
        {(value.startDate || value.endDate) && (
          <span
            role="button"
            tabIndex={0}
            onClick={(e) => {
              e.stopPropagation();
              handleClear();
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter' || e.key === ' ') {
                e.stopPropagation();
                handleClear();
              }
            }}
            className="ml-1 p-0.5 rounded-full hover:bg-slate-200 text-slate-400 hover:text-slate-600"
            title="Limpar filtro de data"
          >
            <X className="w-3 h-3" />
          </span>
        )}
      </button>

      {open &&
        typeof document !== 'undefined' &&
        createPortal(
          <div
            ref={popoverRef}
            style={{ top: popoverCoords.top, left: popoverCoords.left }}
            className="fixed z-[9999] bg-white rounded-2xl border border-slate-200 shadow-2xl p-4 w-[320px] sm:w-[490px] flex flex-col sm:flex-row gap-4"
          >
          {/* Quick Presets */}
          <div className="flex sm:flex-col gap-1.5 flex-wrap sm:w-36 sm:border-r sm:border-slate-100 sm:pr-3">
            <span className="hidden sm:block text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-1">
              Atalhos
            </span>
            {presets.map((p) => {
              const isSelected = value.presetLabel === p.label;
              return (
                <button
                  key={p.label}
                  type="button"
                  onClick={p.action}
                  className={`text-left px-2.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
                    isSelected
                      ? 'bg-brand-50 text-brand-700 font-semibold'
                      : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900'
                  }`}
                >
                  {p.label}
                </button>
              );
            })}
          </div>

          {/* Calendar Grid */}
          <div className="flex-1">
            <div className="flex items-center justify-between mb-3">
              <button
                type="button"
                onClick={handlePrevMonth}
                className="p-1.5 rounded-lg hover:bg-slate-100 text-slate-600 transition-colors"
                aria-label="Mês anterior"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <span className="text-xs font-bold text-slate-800">
                {MONTHS_PT[viewMonth]} {viewYear}
              </span>
              <button
                type="button"
                onClick={handleNextMonth}
                className="p-1.5 rounded-lg hover:bg-slate-100 text-slate-600 transition-colors"
                aria-label="Próximo mês"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>

            <div className="grid grid-cols-7 gap-0.5 text-center mb-1">
              {WEEKDAYS.map((w) => (
                <div
                  key={w}
                  className="text-[10px] font-semibold text-slate-400 py-1"
                >
                  {w}
                </div>
              ))}
            </div>

            <div className="grid grid-cols-7 gap-0.5">
              {calendarDays.map((cell) => {
                const isStart = draftStart === cell.iso;
                const isEnd = effectiveEnd === cell.iso;
                const inRange =
                  draftStart &&
                  effectiveEnd &&
                  cell.iso > draftStart &&
                  cell.iso < effectiveEnd;
                const isToday = cell.iso === todayIso;

                return (
                  <button
                    key={cell.iso}
                    type="button"
                    onClick={() => handleDayClick(cell.iso)}
                    onMouseEnter={() => {
                      if (draftStart && !draftEnd) {
                        setHoverDate(cell.iso);
                      }
                    }}
                    onMouseLeave={() => setHoverDate(null)}
                    className={`h-8 text-xs rounded-lg flex items-center justify-center transition-colors relative ${
                      isStart || isEnd
                        ? 'bg-brand-600 text-white font-bold shadow-sm'
                        : inRange
                        ? 'bg-brand-50 text-brand-700 font-medium rounded-none'
                        : !cell.inMonth
                        ? 'text-slate-300 hover:bg-slate-50'
                        : 'text-slate-700 hover:bg-slate-100 font-medium'
                    } ${isToday && !isStart && !isEnd ? 'ring-1 ring-brand-400' : ''}`}
                  >
                    {cell.day}
                  </button>
                );
              })}
            </div>

            <div className="mt-3 pt-3 border-t border-slate-100 flex items-center justify-between gap-2">
              <span className="text-[11px] text-slate-500">
                {draftStart
                  ? draftEnd
                    ? `${formatBrDate(draftStart)} – ${formatBrDate(draftEnd)}`
                    : `Início: ${formatBrDate(draftStart)}`
                  : 'Selecione o período'}
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={handleClear}
                  className="px-2.5 py-1.5 text-xs font-medium text-slate-500 hover:text-slate-800 rounded-lg hover:bg-slate-100"
                >
                  Limpar
                </button>
                <button
                  type="button"
                  onClick={handleApply}
                  disabled={!draftStart}
                  className="px-3 py-1.5 text-xs font-semibold text-white bg-brand-600 hover:bg-brand-700 disabled:opacity-40 rounded-lg transition-colors"
                >
                  Aplicar
                </button>
              </div>
            </div>
          </div>
        </div>,
          document.body
        )}
    </div>
  );
};
