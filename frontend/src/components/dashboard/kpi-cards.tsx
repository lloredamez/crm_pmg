'use client';

import React from 'react';
import {
  ArrowUpRight,
  ArrowDownRight,
  Clock,
  Users,
  CheckCircle2,
  XCircle,
  TrendingUp,
  DollarSign,
  Timer,
  ShieldCheck,
} from 'lucide-react';
import { formatCurrency } from '@/lib/utils';

interface KpiCardsProps {
  totalLeads: number;
  assignedLeads: number;
  convertedLeads: number;
  lostLeads?: number;
  totalValorLiberado?: number;
  valorLiberadoAtivos?: number;
  valorLiberadoConvertidos?: number;
  valorLiberadoPerdidos?: number;
  prevTotalLeads?: number | null;
  prevConvertedLeads?: number | null;
  prevLostLeads?: number | null;
  conversionRate?: number;
  avgTicket?: number;
  avgFirstContactMinutes?: number | null;
  slaComplianceRate?: number;
  totalSlaBreaches?: number;
  showExtendedMetrics?: boolean;
}

function calcDelta(current: number, prev?: number | null): { text: string; positive: boolean } | null {
  if (prev === undefined || prev === null) return null;
  if (prev === 0) {
    if (current === 0) return { text: '0%', positive: true };
    return { text: '+100%', positive: true };
  }
  const diff = ((current - prev) / prev) * 100;
  const rounded = Math.abs(diff).toFixed(1).replace(/\.0$/, '');
  return {
    text: `${diff >= 0 ? '+' : '-'}${rounded}%`,
    positive: diff >= 0,
  };
}

export const KpiCards: React.FC<KpiCardsProps> = ({
  totalLeads,
  assignedLeads,
  convertedLeads,
  lostLeads = 0,
  totalValorLiberado = 0,
  valorLiberadoAtivos = 0,
  valorLiberadoConvertidos = 0,
  valorLiberadoPerdidos = 0,
  prevTotalLeads = null,
  prevConvertedLeads = null,
  prevLostLeads = null,
  conversionRate,
  avgTicket,
  avgFirstContactMinutes,
  slaComplianceRate,
  totalSlaBreaches,
  showExtendedMetrics = false,
}) => {
  const totalDelta = calcDelta(totalLeads, prevTotalLeads);
  const convertedDelta = calcDelta(convertedLeads, prevConvertedLeads);
  const lostDelta = calcDelta(lostLeads, prevLostLeads);

  const cards = [
    {
      title: 'Total Leads',
      value: totalLeads.toString(),
      delta: totalDelta,
      invertColor: false,
      subtitle: `Total Liberado: ${formatCurrency(totalValorLiberado)}`,
      icon: Users,
    },
    {
      title: 'Atendimentos Ativos SLA',
      value: assignedLeads.toString(),
      delta: null,
      invertColor: false,
      subtitle: `Total Liberado: ${formatCurrency(valorLiberadoAtivos)}`,
      icon: Clock,
    },
    {
      title: 'Leads Convertidos',
      value: convertedLeads.toString(),
      delta: convertedDelta,
      invertColor: false,
      subtitle: `Total Liberado: ${formatCurrency(valorLiberadoConvertidos)}`,
      icon: CheckCircle2,
    },
    {
      title: 'Leads Perdidos',
      value: lostLeads.toString(),
      delta: lostDelta,
      invertColor: true,
      subtitle: `Total Perdido: ${formatCurrency(valorLiberadoPerdidos)}`,
      icon: XCircle,
    },
  ];

  return (
    <div className="space-y-3 mb-6">
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {cards.map((card, idx) => {
          const Icon = card.icon;
          const isGood = card.delta
            ? card.invertColor
              ? !card.delta.positive
              : card.delta.positive
            : true;

          return (
            <div
              key={idx}
              className="bg-white rounded-2xl p-5 border border-slate-100 shadow-sm hover:shadow-md transition-shadow duration-200"
            >
              <div className="flex items-center justify-between mb-3">
                <span className="text-slate-500 font-medium text-xs tracking-wide uppercase">
                  {card.title}
                </span>
                <div className="p-2 rounded-xl bg-slate-50 border border-slate-100 text-slate-600">
                  <Icon className="w-4 h-4 text-brand-600" />
                </div>
              </div>

              <div className="flex items-baseline justify-between gap-2">
                <h3 className="text-2xl font-bold text-slate-900 tracking-tight">
                  {card.value}
                </h3>
                {card.delta && (
                  <span
                    className={`inline-flex items-center gap-0.5 text-[11px] font-semibold px-2 py-0.5 rounded-full ${
                      isGood
                        ? 'bg-emerald-50 text-emerald-700'
                        : 'bg-rose-50 text-rose-700'
                    }`}
                    title="Variação em relação ao período anterior"
                  >
                    {card.delta.positive ? (
                      <ArrowUpRight className="w-3 h-3" />
                    ) : (
                      <ArrowDownRight className="w-3 h-3" />
                    )}
                    {card.delta.text}
                  </span>
                )}
              </div>

              <p className="text-slate-400 text-xs mt-2 font-normal">
                {card.subtitle}
              </p>
            </div>
          );
        })}
      </div>

      {showExtendedMetrics && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="bg-white rounded-2xl px-4 py-3.5 border border-slate-100 shadow-sm flex items-center justify-between">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                Taxa de Conversão
              </p>
              <p className="text-lg font-bold text-slate-900 mt-0.5">
                {(conversionRate ?? 0).toFixed(1)}%
              </p>
            </div>
            <div className="p-2 rounded-xl bg-emerald-50 text-emerald-600">
              <TrendingUp className="w-4 h-4" />
            </div>
          </div>

          <div className="bg-white rounded-2xl px-4 py-3.5 border border-slate-100 shadow-sm flex items-center justify-between">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                Ticket Médio
              </p>
              <p className="text-lg font-bold text-slate-900 mt-0.5">
                {formatCurrency(avgTicket ?? 0)}
              </p>
            </div>
            <div className="p-2 rounded-xl bg-indigo-50 text-indigo-600">
              <DollarSign className="w-4 h-4" />
            </div>
          </div>

          <div className="bg-white rounded-2xl px-4 py-3.5 border border-slate-100 shadow-sm flex items-center justify-between">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                TMR 1º Atendimento
              </p>
              <p className="text-lg font-bold text-slate-900 mt-0.5">
                {avgFirstContactMinutes !== null && avgFirstContactMinutes !== undefined
                  ? `${avgFirstContactMinutes.toFixed(1)} min`
                  : '—'}
              </p>
            </div>
            <div className="p-2 rounded-xl bg-amber-50 text-amber-600">
              <Timer className="w-4 h-4" />
            </div>
          </div>

          <div className="bg-white rounded-2xl px-4 py-3.5 border border-slate-100 shadow-sm flex items-center justify-between">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                Cumprimento de SLA
              </p>
              <div className="flex items-baseline gap-2 mt-0.5">
                <p className="text-lg font-bold text-slate-900">
                  {(slaComplianceRate ?? 100).toFixed(1)}%
                </p>
                {typeof totalSlaBreaches === 'number' && (
                  <span className="text-[11px] text-slate-400">
                    ({totalSlaBreaches} estouros)
                  </span>
                )}
              </div>
            </div>
            <div className="p-2 rounded-xl bg-sky-50 text-sky-600">
              <ShieldCheck className="w-4 h-4" />
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
