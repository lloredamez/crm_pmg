'use client';

import React, { useState } from 'react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  Cell,
} from 'recharts';
import { DashboardAnalyticsResponse } from '@/features/leads/api';
import { formatCurrency } from '@/lib/utils';
import {
  Filter,
  AlertTriangle,
  Building2,
  Landmark,
  Share2,
  ShieldAlert,
} from 'lucide-react';

interface DashboardInsightsProps {
  analytics?: DashboardAnalyticsResponse;
  isLoading?: boolean;
}

const FUNNEL_COLORS = ['#6366f1', '#3b82f6', '#0ea5e9', '#14b8a6', '#10b981'];

export const DashboardInsights: React.FC<DashboardInsightsProps> = ({
  analytics,
  isLoading = false,
}) => {
  const [breakdownTab, setBreakdownTab] = useState<'channel' | 'bank' | 'unit'>('channel');

  if (isLoading && !analytics) {
    return (
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6 mb-6">
        <div className="bg-white rounded-3xl p-6 border border-slate-100 shadow-sm h-72 animate-pulse" />
        <div className="bg-white rounded-3xl p-6 border border-slate-100 shadow-sm h-72 animate-pulse" />
      </div>
    );
  }

  if (!analytics) return null;

  const { funnel, loss_reasons, by_channel, by_bank, by_unit, sla_breakdown, summary } =
    analytics;

  return (
    <div className="space-y-6 mb-6">
      {/* Row 1: Funil de Conversão + Motivos de Perda */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Funil de Conversão */}
        <div className="bg-white rounded-3xl p-6 border border-slate-100 shadow-sm">
          <div className="flex items-center justify-between mb-5">
            <div>
              <h3 className="font-bold text-slate-900 text-base flex items-center gap-2">
                <Filter className="w-4 h-4 text-brand-600" />
                Funil de Conversão
              </h3>
              <p className="text-xs text-slate-400">
                Passagem dos leads desde a entrada até o fechamento
              </p>
            </div>
            <span className="text-xs font-bold text-emerald-700 bg-emerald-50 px-2.5 py-1 rounded-full">
              Conv. Geral: {summary.conversion_rate.toFixed(1)}%
            </span>
          </div>

          <div className="space-y-3">
            {funnel.map((stage, idx) => (
              <div key={stage.stage} className="space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-slate-700">{stage.label}</span>
                  <span className="font-semibold text-slate-900">
                    {stage.count}{' '}
                    <span className="text-slate-400 font-normal">
                      ({stage.percentage.toFixed(1)}%)
                    </span>
                  </span>
                </div>
                <div className="w-full bg-slate-100 rounded-full h-2.5 overflow-hidden">
                  <div
                    className="h-full rounded-full transition-all duration-500"
                    style={{
                      width: `${Math.min(100, Math.max(stage.percentage, stage.count > 0 ? 3 : 0))}%`,
                      backgroundColor: FUNNEL_COLORS[idx % FUNNEL_COLORS.length],
                    }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Motivos de Perda / Tabulações */}
        <div className="bg-white rounded-3xl p-6 border border-slate-100 shadow-sm">
          <div className="flex items-center justify-between mb-5">
            <div>
              <h3 className="font-bold text-slate-900 text-base flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 text-rose-500" />
                Principais Motivos de Perda
              </h3>
              <p className="text-xs text-slate-400">
                Distribuição das tabulações negativas no período
              </p>
            </div>
            <span className="text-xs font-semibold text-slate-500">
              {summary.lost_leads} perdidos
            </span>
          </div>

          {loss_reasons.length === 0 ? (
            <div className="h-48 flex items-center justify-center text-xs text-slate-400">
              Nenhuma tabulação de perda registrada neste período.
            </div>
          ) : (
            <div className="h-52 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={loss_reasons}
                  layout="vertical"
                  margin={{ top: 0, right: 16, left: 10, bottom: 0 }}
                >
                  <CartesianGrid strokeDasharray="3 3" horizontal={false} stroke="#f1f5f9" />
                  <XAxis
                    type="number"
                    axisLine={false}
                    tickLine={false}
                    tick={{ fill: '#94a3b8', fontSize: 11 }}
                  />
                  <YAxis
                    type="category"
                    dataKey="name"
                    width={130}
                    axisLine={false}
                    tickLine={false}
                    tick={{ fill: '#475569', fontSize: 11 }}
                  />
                  <Tooltip
                    formatter={(val: any, _name: any, props: any) => [
                      `${val} leads (${props?.payload?.percentage ?? 0}%)`,
                      'Quantidade',
                    ]}
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      border: 'none',
                      borderRadius: '12px',
                      color: '#fff',
                      fontSize: '12px',
                    }}
                  />
                  <Bar dataKey="count" radius={[0, 6, 6, 0]} barSize={16}>
                    {loss_reasons.map((_, i) => (
                      <Cell key={i} fill={i === 0 ? '#f43f5e' : '#fb7185'} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>

      {/* Row 2: Breakdown (Canal / Banco / Unidade) + Saúde de SLA */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Canal / Banco / Unidade */}
        <div className="lg:col-span-2 bg-white rounded-3xl p-6 border border-slate-100 shadow-sm">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-5">
            <div>
              <h3 className="font-bold text-slate-900 text-base">
                Detalhamento Financeiro & Conversão
              </h3>
              <p className="text-xs text-slate-400">
                Compare volume, taxa de fechamento e valor liberado por dimensão
              </p>
            </div>

            <div className="inline-flex bg-slate-100 p-1 rounded-xl text-xs font-medium self-start">
              <button
                type="button"
                onClick={() => setBreakdownTab('channel')}
                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg transition-colors ${
                  breakdownTab === 'channel'
                    ? 'bg-white text-slate-900 shadow-sm font-semibold'
                    : 'text-slate-500 hover:text-slate-800'
                }`}
              >
                <Share2 className="w-3.5 h-3.5" />
                Canais
              </button>
              <button
                type="button"
                onClick={() => setBreakdownTab('bank')}
                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg transition-colors ${
                  breakdownTab === 'bank'
                    ? 'bg-white text-slate-900 shadow-sm font-semibold'
                    : 'text-slate-500 hover:text-slate-800'
                }`}
              >
                <Landmark className="w-3.5 h-3.5" />
                Bancos
              </button>
              <button
                type="button"
                onClick={() => setBreakdownTab('unit')}
                className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg transition-colors ${
                  breakdownTab === 'unit'
                    ? 'bg-white text-slate-900 shadow-sm font-semibold'
                    : 'text-slate-500 hover:text-slate-800'
                }`}
              >
                <Building2 className="w-3.5 h-3.5" />
                Unidades
              </button>
            </div>
          </div>

          <div className="overflow-x-auto">
            {breakdownTab === 'channel' && (
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-slate-100 text-[11px] uppercase text-slate-400">
                    <th className="py-2.5 pr-4 font-semibold">Canal</th>
                    <th className="py-2.5 px-3 text-center font-semibold">Leads</th>
                    <th className="py-2.5 px-3 text-center font-semibold">Vendas</th>
                    <th className="py-2.5 px-3 text-center font-semibold">Conversão</th>
                    <th className="py-2.5 pl-3 text-right font-semibold">Valor Liberado</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-50">
                  {by_channel.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="py-8 text-center text-slate-400">
                        Nenhum dado de canal no período.
                      </td>
                    </tr>
                  ) : (
                    by_channel.map((c) => (
                      <tr key={c.channel} className="hover:bg-slate-50/70">
                        <td className="py-2.5 pr-4 font-semibold text-slate-800">
                          {c.channel}
                        </td>
                        <td className="py-2.5 px-3 text-center text-slate-600">{c.total}</td>
                        <td className="py-2.5 px-3 text-center font-semibold text-emerald-600">
                          {c.converted}
                        </td>
                        <td className="py-2.5 px-3 text-center">
                          <span className="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 font-semibold">
                            {c.conversion_rate.toFixed(1)}%
                          </span>
                        </td>
                        <td className="py-2.5 pl-3 text-right font-bold text-slate-900">
                          {formatCurrency(c.valor_liberado)}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            )}

            {breakdownTab === 'bank' && (
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-slate-100 text-[11px] uppercase text-slate-400">
                    <th className="py-2.5 pr-4 font-semibold">Banco</th>
                    <th className="py-2.5 px-3 text-center font-semibold">Leads</th>
                    <th className="py-2.5 px-3 text-center font-semibold">Vendas</th>
                    <th className="py-2.5 px-3 text-right font-semibold">Ticket Médio</th>
                    <th className="py-2.5 pl-3 text-right font-semibold">Valor Liberado</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-50">
                  {by_bank.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="py-8 text-center text-slate-400">
                        Nenhum dado de banco no período.
                      </td>
                    </tr>
                  ) : (
                    by_bank.map((b) => (
                      <tr key={b.banco} className="hover:bg-slate-50/70">
                        <td className="py-2.5 pr-4 font-semibold text-slate-800">
                          {b.banco}
                        </td>
                        <td className="py-2.5 px-3 text-center text-slate-600">{b.total}</td>
                        <td className="py-2.5 px-3 text-center font-semibold text-emerald-600">
                          {b.converted}
                        </td>
                        <td className="py-2.5 px-3 text-right text-slate-600">
                          {formatCurrency(b.avg_ticket)}
                        </td>
                        <td className="py-2.5 pl-3 text-right font-bold text-slate-900">
                          {formatCurrency(b.valor_liberado)}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            )}

            {breakdownTab === 'unit' && (
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-slate-100 text-[11px] uppercase text-slate-400">
                    <th className="py-2.5 pr-4 font-semibold">Unidade</th>
                    <th className="py-2.5 px-3 text-center font-semibold">Leads</th>
                    <th className="py-2.5 px-3 text-center font-semibold">Vendas</th>
                    <th className="py-2.5 px-3 text-center font-semibold">Conv.</th>
                    <th className="py-2.5 px-3 text-center font-semibold">SLA Estourado</th>
                    <th className="py-2.5 pl-3 text-right font-semibold">Valor Liberado</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-50">
                  {by_unit.length === 0 ? (
                    <tr>
                      <td colSpan={6} className="py-8 text-center text-slate-400">
                        Nenhum dado de unidade no período.
                      </td>
                    </tr>
                  ) : (
                    by_unit.map((u) => (
                      <tr key={u.unit_name} className="hover:bg-slate-50/70">
                        <td className="py-2.5 pr-4 font-semibold text-slate-800">
                          {u.unit_name}
                        </td>
                        <td className="py-2.5 px-3 text-center text-slate-600">{u.total}</td>
                        <td className="py-2.5 px-3 text-center font-semibold text-emerald-600">
                          {u.converted}
                        </td>
                        <td className="py-2.5 px-3 text-center">
                          <span className="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 font-semibold">
                            {u.conversion_rate.toFixed(1)}%
                          </span>
                        </td>
                        <td className="py-2.5 px-3 text-center">
                          <span
                            className={`px-2 py-0.5 rounded-full font-semibold ${
                              u.sla_breaches > 0
                                ? 'bg-rose-50 text-rose-700'
                                : 'bg-slate-100 text-slate-500'
                            }`}
                          >
                            {u.sla_breaches}
                          </span>
                        </td>
                        <td className="py-2.5 pl-3 text-right font-bold text-slate-900">
                          {formatCurrency(u.valor_liberado)}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            )}
          </div>
        </div>

        {/* Saúde de SLA */}
        <div className="bg-white rounded-3xl p-6 border border-slate-100 shadow-sm flex flex-col justify-between">
          <div>
            <h3 className="font-bold text-slate-900 text-base flex items-center gap-2">
              <ShieldAlert className="w-4 h-4 text-amber-500" />
              Raio-X de SLA & Tempos
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Velocidade de atendimento e gargalos de prazo
            </p>

            <div className="mt-5 space-y-3">
              <div className="p-3 rounded-2xl bg-slate-50 border border-slate-100 flex items-center justify-between">
                <span className="text-xs text-slate-600 font-medium">
                  Tempo Médio até Fechamento
                </span>
                <span className="text-sm font-bold text-slate-900">
                  {summary.avg_resolution_hours !== null &&
                  summary.avg_resolution_hours !== undefined
                    ? `${summary.avg_resolution_hours.toFixed(1)} h`
                    : '—'}
                </span>
              </div>

              <div className="p-3 rounded-2xl bg-amber-50/60 border border-amber-100 flex items-center justify-between">
                <span className="text-xs text-amber-900 font-medium">
                  Timeout 1º Contato
                </span>
                <span className="text-sm font-bold text-amber-700">
                  {sla_breakdown.first_contact_timeout}
                </span>
              </div>

              <div className="p-3 rounded-2xl bg-rose-50/60 border border-rose-100 flex items-center justify-between">
                <span className="text-xs text-rose-900 font-medium">
                  Timeout Tabulação
                </span>
                <span className="text-sm font-bold text-rose-700">
                  {sla_breakdown.disposition_timeout}
                </span>
              </div>

              <div className="grid grid-cols-2 gap-2.5 pt-1">
                <div className="p-3 rounded-2xl bg-slate-50 border border-slate-100 text-center">
                  <p className="text-[11px] text-slate-500">Realocados</p>
                  <p className="text-base font-bold text-slate-800 mt-0.5">
                    {sla_breakdown.reallocated}
                  </p>
                </div>
                <div className="p-3 rounded-2xl bg-slate-50 border border-slate-100 text-center">
                  <p className="text-[11px] text-slate-500">Expirados</p>
                  <p className="text-base font-bold text-slate-800 mt-0.5">
                    {sla_breakdown.marked_expired}
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
