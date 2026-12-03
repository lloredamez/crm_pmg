'use client';

import React, { useState, useMemo } from 'react';
import { Lead, User } from '@/features/leads/types';
import { formatCurrency } from '@/lib/utils';
import {
  CheckCircle2,
  XCircle,
  Award,
  ArrowUpDown,
  ShieldAlert,
  Timer,
} from 'lucide-react';

import { useAuth } from '@/features/auth/auth-provider';
import { useQuery } from '@tanstack/react-query';
import { fetchAttendantPerformance } from '@/features/leads/api';

interface AttendantPerformanceTableProps {
  leads: Lead[];
  users: User[];
  startDate?: string | null;
  endDate?: string | null;
  unitId?: string;
  channel?: string;
}

type SortKey =
  | 'totalLeads'
  | 'vendas'
  | 'perdas'
  | 'conversionRate'
  | 'avgTicket'
  | 'slaBreaches'
  | 'valorTotalLiberado';

export const AttendantPerformanceTable: React.FC<AttendantPerformanceTableProps> = ({
  leads,
  users,
  startDate = null,
  endDate = null,
  unitId = 'all',
  channel = 'all',
}) => {
  const { user: currentUser } = useAuth();
  const [sortKey, setSortKey] = useState<SortKey>('vendas');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');

  const { data: perfResponse } = useQuery({
    queryKey: ['attendant-performance', startDate, endDate, unitId, channel],
    queryFn: () =>
      fetchAttendantPerformance({
        startDate,
        endDate,
        unitId,
        channel,
      }),
    enabled: !!currentUser,
    refetchInterval: 10000,
  });

  const handleSort = (key: SortKey) => {
    if (sortKey === key) {
      setSortDir((d) => (d === 'desc' ? 'asc' : 'desc'));
    } else {
      setSortKey(key);
      setSortDir('desc');
    }
  };

  const performanceData = useMemo(() => {
    const items = (perfResponse?.items || []).map((item) => ({
      id: String(item.id),
      name: item.name,
      email: item.email || '',
      role: item.role || 'attendant',
      status: item.status || 'offline',
      totalLeads: item.total_leads,
      vendas: item.vendas,
      perdas: item.perdas,
      outros: item.outros,
      valorTotalLiberado: item.valor_total_liberado,
      conversionRate: item.conversion_rate ?? 0,
      avgTicket: item.avg_ticket ?? 0,
      avgFirstContactMinutes: item.avg_first_contact_minutes ?? null,
      slaBreaches: item.sla_breaches ?? 0,
    }));

    return items.sort((a, b) => {
      const valA = a[sortKey] ?? 0;
      const valB = b[sortKey] ?? 0;
      if (valA !== valB) {
        return sortDir === 'desc' ? valB - valA : valA - valB;
      }
      return b.valorTotalLiberado - a.valorTotalLiberado;
    });
  }, [perfResponse, sortKey, sortDir]);

  const totals = useMemo(() => {
    const acc = performanceData.reduce(
      (sum, curr) => {
        sum.totalLeads += curr.totalLeads;
        sum.vendas += curr.vendas;
        sum.perdas += curr.perdas;
        sum.slaBreaches += curr.slaBreaches;
        sum.valorTotalLiberado += curr.valorTotalLiberado;
        return sum;
      },
      { totalLeads: 0, vendas: 0, perdas: 0, slaBreaches: 0, valorTotalLiberado: 0 }
    );
    return {
      ...acc,
      conversionRate:
        acc.totalLeads > 0 ? ((acc.vendas / acc.totalLeads) * 100).toFixed(1) : '0.0',
      avgTicket: acc.vendas > 0 ? acc.valorTotalLiberado / acc.vendas : 0,
    };
  }, [performanceData]);

  const SortButton = ({
    label,
    column,
    align = 'center',
  }: {
    label: string;
    column: SortKey;
    align?: 'left' | 'center' | 'right';
  }) => (
    <button
      type="button"
      onClick={() => handleSort(column)}
      className={`inline-flex items-center gap-1 hover:text-slate-900 transition-colors ${
        align === 'right' ? 'justify-end' : align === 'center' ? 'justify-center' : 'justify-start'
      } ${sortKey === column ? 'text-brand-700 font-bold' : ''}`}
    >
      <span>{label}</span>
      <ArrowUpDown className="w-3 h-3 opacity-60" />
    </button>
  );

  return (
    <div className="bg-white rounded-3xl border border-slate-100 shadow-sm p-6 mb-8">
      {/* Table Header */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-5 pb-4 border-b border-slate-100">
        <div>
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-xl bg-brand-100 text-brand-700 flex items-center justify-center font-bold">
              <Award className="w-4 h-4" />
            </div>
            <h3 className="text-base font-bold text-slate-900">
              Ranking & Desempenho por Atendente
            </h3>
          </div>
          <p className="text-xs text-slate-400 mt-1">
            Conversão, ticket médio, tempo de 1º atendimento, estouros de SLA e valor liberado no período selecionado.
          </p>
        </div>
      </div>

      {/* Performance Grid Table */}
      <div className="overflow-x-auto rounded-2xl border border-slate-100">
        <table className="w-full text-left border-collapse">
          <thead>
            <tr className="bg-slate-50/80 border-b border-slate-100 text-slate-500 text-[11px] font-semibold tracking-wider uppercase">
              <th className="py-3.5 px-4">Atendente</th>
              <th className="py-3.5 px-3 text-center">Status</th>
              <th className="py-3.5 px-3 text-center">
                <SortButton label="Leads" column="totalLeads" />
              </th>
              <th className="py-3.5 px-3 text-center">
                <SortButton label="Vendas" column="vendas" />
              </th>
              <th className="py-3.5 px-3 text-center">
                <SortButton label="Perdas" column="perdas" />
              </th>
              <th className="py-3.5 px-3 text-center">
                <SortButton label="Conversão" column="conversionRate" />
              </th>
              <th className="py-3.5 px-3 text-center">TMR 1º Contato</th>
              <th className="py-3.5 px-3 text-center">
                <SortButton label="SLA Estourado" column="slaBreaches" />
              </th>
              <th className="py-3.5 px-3 text-right">
                <SortButton label="Ticket Médio" column="avgTicket" align="right" />
              </th>
              <th className="py-3.5 px-4 text-right">
                <SortButton label="Valor Liberado" column="valorTotalLiberado" align="right" />
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 text-slate-700 text-xs">
            {performanceData.length > 0 ? (
              performanceData.map((item) => (
                <tr key={item.id} className="hover:bg-slate-50/60 transition-colors">
                  <td className="py-3.5 px-4">
                    <div className="flex items-center gap-3">
                      <div className="w-8 h-8 rounded-full bg-slate-900 text-white font-bold text-xs flex items-center justify-center shadow-xs shrink-0">
                        {item.name.substring(0, 2).toUpperCase()}
                      </div>
                      <div>
                        <div className="font-semibold text-slate-900 text-xs">{item.name}</div>
                        {item.email && (
                          <div className="text-[10px] text-slate-400">{item.email}</div>
                        )}
                      </div>
                    </div>
                  </td>

                  <td className="py-3.5 px-3 text-center">
                    <span
                      className={`inline-flex items-center gap-1.5 font-semibold px-2.5 py-1 rounded-full text-[11px] ${
                        item.status === 'online'
                          ? 'bg-emerald-50 text-emerald-700 border border-emerald-200/80'
                          : item.status === 'busy'
                          ? 'bg-amber-50 text-amber-700 border border-amber-200/80'
                          : 'bg-slate-100 text-slate-600 border border-slate-200/80'
                      }`}
                    >
                      <span
                        className={`w-2 h-2 rounded-full ${
                          item.status === 'online'
                            ? 'bg-emerald-500 animate-pulse'
                            : item.status === 'busy'
                            ? 'bg-amber-500'
                            : 'bg-slate-400'
                        }`}
                      />
                      {item.status === 'online'
                        ? 'Online'
                        : item.status === 'busy'
                        ? 'Ocupado'
                        : 'Offline'}
                    </span>
                  </td>

                  <td className="py-3.5 px-3 text-center font-medium text-slate-700">
                    {item.totalLeads}
                  </td>

                  <td className="py-3.5 px-3 text-center">
                    <span className="inline-flex items-center gap-1 font-bold text-emerald-700 bg-emerald-50 border border-emerald-200/80 px-2.5 py-1 rounded-full text-xs">
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                      {item.vendas}
                    </span>
                  </td>

                  <td className="py-3.5 px-3 text-center">
                    <span className="inline-flex items-center gap-1 font-semibold text-rose-700 bg-rose-50 border border-rose-200/80 px-2.5 py-1 rounded-full text-xs">
                      <XCircle className="w-3.5 h-3.5 text-rose-500" />
                      {item.perdas}
                    </span>
                  </td>

                  <td className="py-3.5 px-3 text-center">
                    <span className="px-2 py-0.5 rounded-full bg-indigo-50 text-indigo-700 font-semibold">
                      {item.conversionRate.toFixed(1)}%
                    </span>
                  </td>

                  <td className="py-3.5 px-3 text-center text-slate-600">
                    {item.avgFirstContactMinutes !== null &&
                    item.avgFirstContactMinutes !== undefined ? (
                      <span className="inline-flex items-center gap-1">
                        <Timer className="w-3 h-3 text-amber-500" />
                        {item.avgFirstContactMinutes.toFixed(1)} min
                      </span>
                    ) : (
                      '—'
                    )}
                  </td>

                  <td className="py-3.5 px-3 text-center">
                    <span
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full font-semibold ${
                        item.slaBreaches > 0
                          ? 'bg-rose-50 text-rose-700'
                          : 'bg-slate-100 text-slate-500'
                      }`}
                    >
                      {item.slaBreaches > 0 && <ShieldAlert className="w-3 h-3" />}
                      {item.slaBreaches}
                    </span>
                  </td>

                  <td className="py-3.5 px-3 text-right text-slate-700 font-medium">
                    {formatCurrency(item.avgTicket)}
                  </td>

                  <td className="py-3.5 px-4 text-right font-bold text-slate-900 text-xs">
                    {formatCurrency(item.valorTotalLiberado)}
                  </td>
                </tr>
              ))
            ) : (
              <tr>
                <td colSpan={10} className="py-8 text-center text-slate-400 text-xs">
                  Nenhum registro de atendimento encontrado no período selecionado.
                </td>
              </tr>
            )}
          </tbody>

          {performanceData.length > 0 && (
            <tfoot>
              <tr className="bg-slate-100/80 font-bold text-slate-900 border-t-2 border-slate-200 text-xs">
                <td className="py-3.5 px-4 uppercase tracking-wider text-[11px] font-bold text-slate-700">
                  Total Geral
                </td>
                <td className="py-3.5 px-3 text-center text-slate-400 font-normal">-</td>
                <td className="py-3.5 px-3 text-center">{totals.totalLeads}</td>
                <td className="py-3.5 px-3 text-center text-emerald-700 font-bold">
                  {totals.vendas}
                </td>
                <td className="py-3.5 px-3 text-center text-rose-700 font-bold">
                  {totals.perdas}
                </td>
                <td className="py-3.5 px-3 text-center">{totals.conversionRate}%</td>
                <td className="py-3.5 px-3 text-center text-slate-400 font-normal">-</td>
                <td className="py-3.5 px-3 text-center text-rose-700">
                  {totals.slaBreaches}
                </td>
                <td className="py-3.5 px-3 text-right text-slate-700">
                  {formatCurrency(totals.avgTicket)}
                </td>
                <td className="py-3.5 px-4 text-right text-brand-700 font-extrabold text-sm">
                  {formatCurrency(totals.valorTotalLiberado)}
                </td>
              </tr>
            </tfoot>
          )}
        </table>
      </div>
    </div>
  );
};
