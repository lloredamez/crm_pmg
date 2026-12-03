'use client';

import React, { useState } from 'react';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
} from 'recharts';
import { AnalyticsTimelinePoint } from '@/features/leads/api';
import { formatCurrency } from '@/lib/utils';

interface AnalyticsChartProps {
  data?: AnalyticsTimelinePoint[];
  isLoading?: boolean;
}

const CustomTooltip = ({ active, payload, label, mode }: any) => {
  if (active && payload && payload.length) {
    const point = payload[0]?.payload as AnalyticsTimelinePoint;
    return (
      <div className="bg-slate-900 text-white p-3 rounded-xl shadow-xl text-xs border border-slate-800 space-y-1">
        <span className="inline-block bg-indigo-600 text-white text-[10px] font-bold px-2 py-0.5 rounded-md mb-1">
          {point?.date || label}
        </span>
        {mode === 'volume' ? (
          <>
            <div className="flex items-center justify-between gap-4 text-indigo-300">
              <span className="flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-indigo-400"></span>
                Recebidos:
              </span>
              <span className="font-bold text-white">{point?.total ?? 0}</span>
            </div>
            <div className="flex items-center justify-between gap-4 text-emerald-400">
              <span className="flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-emerald-400"></span>
                Convertidos:
              </span>
              <span className="font-bold text-white">{point?.converted ?? 0}</span>
            </div>
            <div className="flex items-center justify-between gap-4 text-rose-400">
              <span className="flex items-center gap-1.5">
                <span className="w-2 h-2 rounded-full bg-rose-400"></span>
                Perdidos:
              </span>
              <span className="font-bold text-white">{point?.lost ?? 0}</span>
            </div>
          </>
        ) : (
          <div className="flex items-center justify-between gap-4 text-emerald-400">
            <span className="flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-emerald-400"></span>
              Valor Liberado:
            </span>
            <span className="font-bold text-white">
              {formatCurrency(point?.valor_liberado ?? 0)}
            </span>
          </div>
        )}
      </div>
    );
  }
  return null;
};

export const AnalyticsChart: React.FC<AnalyticsChartProps> = ({
  data = [],
  isLoading = false,
}) => {
  const [mode, setMode] = useState<'volume' | 'valor'>('volume');

  return (
    <div className="bg-white rounded-3xl p-6 border border-slate-100 shadow-sm mb-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-6">
        <div>
          <h3 className="font-bold text-slate-900 text-base">
            Evolução Temporal de Leads & Receita
          </h3>
          <p className="text-xs text-slate-400">
            Acompanhamento diário de entrada, conversões, perdas e valor liberado
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {/* Mode Toggle */}
          <div className="inline-flex bg-slate-100 p-1 rounded-xl text-xs font-medium">
            <button
              type="button"
              onClick={() => setMode('volume')}
              className={`px-3 py-1 rounded-lg transition-colors ${
                mode === 'volume'
                  ? 'bg-white text-slate-900 shadow-sm font-semibold'
                  : 'text-slate-500 hover:text-slate-800'
              }`}
            >
              Volume de Leads
            </button>
            <button
              type="button"
              onClick={() => setMode('valor')}
              className={`px-3 py-1 rounded-lg transition-colors ${
                mode === 'valor'
                  ? 'bg-white text-slate-900 shadow-sm font-semibold'
                  : 'text-slate-500 hover:text-slate-800'
              }`}
            >
              Valor Liberado (R$)
            </button>
          </div>

          {mode === 'volume' && (
            <div className="flex items-center gap-3 text-xs font-medium">
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-indigo-500"></span>
                <span className="text-slate-600">Recebidos</span>
              </div>
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-emerald-500"></span>
                <span className="text-slate-600">Convertidos</span>
              </div>
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-rose-400"></span>
                <span className="text-slate-600">Perdidos</span>
              </div>
            </div>
          )}
        </div>
      </div>

      {isLoading ? (
        <div className="h-64 w-full flex items-center justify-center text-xs text-slate-400">
          Carregando série histórica...
        </div>
      ) : data.length === 0 ? (
        <div className="h-64 w-full flex items-center justify-center text-xs text-slate-400">
          Nenhum dado encontrado para o período selecionado.
        </div>
      ) : (
        <div className="h-64 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart
              data={data}
              margin={{ top: 10, right: 10, left: mode === 'valor' ? 10 : -20, bottom: 0 }}
            >
              <defs>
                <linearGradient id="colorTotal" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#6366f1" stopOpacity={0.22} />
                  <stop offset="95%" stopColor="#6366f1" stopOpacity={0} />
                </linearGradient>
                <linearGradient id="colorConverted" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#10b981" stopOpacity={0.25} />
                  <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
                </linearGradient>
                <linearGradient id="colorLost" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#f43f5e" stopOpacity={0.18} />
                  <stop offset="95%" stopColor="#f43f5e" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#f1f5f9" />
              <XAxis
                dataKey="label"
                axisLine={false}
                tickLine={false}
                tick={{ fill: '#94a3b8', fontSize: 11 }}
              />
              <YAxis
                axisLine={false}
                tickLine={false}
                tick={{ fill: '#94a3b8', fontSize: 11 }}
                tickFormatter={(v) =>
                  mode === 'valor' ? `R$${(v / 1000).toFixed(0)}k` : String(v)
                }
              />
              <Tooltip content={<CustomTooltip mode={mode} />} />
              {mode === 'volume' ? (
                <>
                  <Area
                    type="monotone"
                    dataKey="total"
                    stroke="#6366f1"
                    strokeWidth={2.5}
                    fillOpacity={1}
                    fill="url(#colorTotal)"
                  />
                  <Area
                    type="monotone"
                    dataKey="converted"
                    stroke="#10b981"
                    strokeWidth={2}
                    fillOpacity={1}
                    fill="url(#colorConverted)"
                  />
                  <Area
                    type="monotone"
                    dataKey="lost"
                    stroke="#f43f5e"
                    strokeWidth={1.75}
                    strokeDasharray="4 4"
                    fillOpacity={1}
                    fill="url(#colorLost)"
                  />
                </>
              ) : (
                <Area
                  type="monotone"
                  dataKey="valor_liberado"
                  stroke="#10b981"
                  strokeWidth={2.5}
                  fillOpacity={1}
                  fill="url(#colorConverted)"
                />
              )}
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
};
