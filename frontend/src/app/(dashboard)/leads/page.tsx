'use client';

import React, { useState, useEffect } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'next/navigation';
import { useAuth } from '@/features/auth/auth-provider';
import { Header } from '@/components/layout/header';
import { KpiCards } from '@/components/dashboard/kpi-cards';
import { AttendantPerformanceTable } from '@/components/dashboard/attendant-performance-table';
import { AnalyticsChart } from '@/components/dashboard/analytics-chart';
import { DateRangePicker, DateRangeValue } from '@/components/dashboard/date-range-picker';
import { DashboardInsights } from '@/components/dashboard/dashboard-insights';
import { LeadTable } from '@/components/leads/lead-table';
import { LeadModal } from '@/components/leads/lead-modal';
import { LeadDetailsModal } from '@/components/leads/lead-details-modal';
import { TabulateLeadModal } from '@/components/leads/tabulate-lead-modal';
import { UserManagement } from '@/components/users/user-management';
import { SettingsPage } from '@/components/settings/settings-page';
import { SimulationsManagement } from '@/components/simulations/simulations-management';
import { LogsModule } from '@/components/logs/logs-module';
import { fetchLeads, fetchUsers, updateUserStatus, reassignLead, bulkReassignLeads, revealLead, claimLead, fetchDashboardAnalytics } from '@/features/leads/api';
import { Building2, Share2, BarChart3 } from 'lucide-react';
import { fetchDispositions } from '@/features/dispositions/api';
import { fetchChannels } from '@/features/channels/api';
import { fetchUnits } from '@/features/units/api';
import { Lead, User, Disposition, Channel, Unit } from '@/features/leads/types';
import { useSocket } from '@/features/socket/socket-provider';

export default function LeadsDashboardPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { socket } = useSocket();
  const { user, isLoading: isAuthLoading, isAttendant, isSupervisor, isAdmin } = useAuth();

  const [activeTab, setActiveTab] = useState('leads');
  const [currentUserStatus, setCurrentUserStatus] = useState('online');
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState('all');
  const [bancoFilter, setBancoFilter] = useState('all');
  const [tabelaFilter, setTabelaFilter] = useState('all');
  const [dispositionFilter, setDispositionFilter] = useState('all');
  const [channelFilter, setChannelFilter] = useState('');
  const [unitFilter, setUnitFilter] = useState('all');
  const [selectedAttendantFilter, setSelectedAttendantFilter] = useState('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedLead, setSelectedLead] = useState<Lead | null>(null);
  const [selectedDetailsLead, setSelectedDetailsLead] = useState<Lead | null>(null);
  const [selectedTabulateLead, setSelectedTabulateLead] = useState<Lead | null>(null);
  const [filterOnlyMyLeads, setFilterOnlyMyLeads] = useState(false);

  // Dashboard global filters (Calendar range, Unit, Channel)
  const [dashboardDateRange, setDashboardDateRange] = useState<DateRangeValue>(() => {
    const end = new Date();
    const start = new Date();
    start.setDate(end.getDate() - 29);
    const fmt = (d: Date) =>
      `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
    return {
      startDate: fmt(start),
      endDate: fmt(end),
      presetLabel: 'Últimos 30 dias',
    };
  });
  const [dashboardUnitFilter, setDashboardUnitFilter] = useState('all');
  const [dashboardChannelFilter, setDashboardChannelFilter] = useState('all');
  const [leadDateRange, setLeadDateRange] = useState<DateRangeValue>({
    startDate: null,
    endDate: null,
    presetLabel: 'Todo o período',
  });

  // Redirect if not authenticated
  useEffect(() => {
    if (!isAuthLoading && !user) {
      router.push('/login');
    }
  }, [isAuthLoading, user, router]);

  // Sync user status state
  useEffect(() => {
    if (user?.status) {
      setCurrentUserStatus(user.status);
    }
  }, [user]);

  // Fetch Users
  const { data: users = [], refetch: refetchUsers } = useQuery<User[]>({
    queryKey: ['users'],
    queryFn: fetchUsers,
    enabled: !!user,
  });

  // Fetch Dispositions
  const { data: dispositions = [] } = useQuery<Disposition[]>({
    queryKey: ['dispositions'],
    queryFn: () => fetchDispositions(false),
    enabled: !!user,
  });

  // Fetch Channels
  const { data: channels = [] } = useQuery<Channel[]>({
    queryKey: ['channels'],
    queryFn: () => fetchChannels(false),
    enabled: !!user,
  });

  // Fetch Units
  const { data: units = [] } = useQuery<Unit[]>({
    queryKey: ['units'],
    queryFn: () => fetchUnits(false),
    enabled: !!user,
  });

  const availableUnits = React.useMemo(() => {
    if (!units || units.length === 0) return [];
    if (user?.role === 'admin') {
      return units.filter((u) => u.is_active !== false);
    }
    if (user?.role === 'manager') {
      const managedIds = user.managed_unit_ids || (user.unit_id ? [user.unit_id] : []);
      if (managedIds.length > 0) {
        return units.filter((u) => managedIds.includes(u.id) && u.is_active !== false);
      }
    }
    if (user?.unit_id) {
      return units.filter((u) => u.id === user.unit_id && u.is_active !== false);
    }
    return units.filter((u) => u.is_active !== false);
  }, [units, user]);

  // Filter channels according to the user's unit/store participation
  // "não todas as lojas participam de todos os canais"
  const availableChannels = React.useMemo(() => {
    if (!channels || channels.length === 0) return [];
    if (user?.role === 'admin') {
      return channels.filter((c) => c.is_active !== false);
    }
    if (user?.role === 'manager') {
      const managedIds = user.managed_unit_ids || (user.unit_id ? [user.unit_id] : []);
      return channels.filter((c) => {
        if (c.is_active === false) return false;
        if (!c.units || c.units.length === 0) return true;
        return c.units.some((u) => managedIds.includes(u.id));
      });
    }
    if (user?.unit_id) {
      return channels.filter((c) => {
        if (c.is_active === false) return false;
        if (!c.units || c.units.length === 0) return true;
        return c.units.some((u) => u.id === user.unit_id);
      });
    }
    return channels.filter((c) => c.is_active !== false);
  }, [channels, user]);

  // Garante que o canal ativo seja sempre um canal específico válido das lojas do usuário (sem opção "todos")
  const effectiveChannelFilter = React.useMemo(() => {
    if (availableChannels.length === 0) return channelFilter;
    const isValid = availableChannels.some(
      (c) => c.code.toLowerCase() === channelFilter.toLowerCase()
    );
    return isValid ? channelFilter : availableChannels[0].code;
  }, [availableChannels, channelFilter]);

  useEffect(() => {
    if (effectiveChannelFilter && effectiveChannelFilter !== channelFilter) {
      setChannelFilter(effectiveChannelFilter);
    }
  }, [effectiveChannelFilter, channelFilter]);

  // Fetch Leads with Role & Custom Header Filters
  const activeAttendantId = isAttendant
    ? (statusFilter === 'new' ? undefined : user?.id)
    : selectedAttendantFilter !== 'all'
    ? selectedAttendantFilter
    : undefined;

  const { data: leadsData, refetch: refetchLeads } = useQuery({
    queryKey: ['leads', page, statusFilter, searchQuery, activeAttendantId, bancoFilter, tabelaFilter, dispositionFilter, effectiveChannelFilter, unitFilter, leadDateRange.startDate, leadDateRange.endDate, activeTab],
    queryFn: () =>
      fetchLeads({
        page,
        limit: activeTab === 'overview' ? 500 : 10,
        status: activeTab === 'overview' ? 'all' : statusFilter,
        search: activeTab === 'overview' ? undefined : searchQuery,
        attendant_id: activeTab === 'overview' ? undefined : activeAttendantId,
        unit_id: activeTab === 'overview' ? undefined : (unitFilter !== 'all' ? unitFilter : undefined),
        banco: activeTab === 'overview' ? undefined : bancoFilter,
        tabela: activeTab === 'overview' ? undefined : tabelaFilter,
        disposition: activeTab === 'overview' ? undefined : dispositionFilter,
        channel: activeTab === 'overview' ? undefined : effectiveChannelFilter,
        start_date: activeTab === 'overview' ? undefined : leadDateRange.startDate,
        end_date: activeTab === 'overview' ? undefined : leadDateRange.endDate,
      }),
    enabled: !!user && (activeTab === 'overview' || !!effectiveChannelFilter),
    refetchInterval: 5000, // Automatic real-time polling fallback
  });

  const { data: analyticsData, isLoading: isAnalyticsLoading } = useQuery({
    queryKey: [
      'dashboard-analytics',
      dashboardDateRange.startDate,
      dashboardDateRange.endDate,
      dashboardUnitFilter,
      dashboardChannelFilter,
    ],
    queryFn: () =>
      fetchDashboardAnalytics({
        startDate: dashboardDateRange.startDate,
        endDate: dashboardDateRange.endDate,
        unitId: dashboardUnitFilter,
        channel: dashboardChannelFilter,
      }),
    enabled: !!user && activeTab === 'overview',
    refetchInterval: 10000,
  });

  // Listen to Socket real-time updates to invalidate queries and refetch automatically
  useEffect(() => {
    if (!socket) return;

    if (user?.id) {
      socket.emit('join_attendant', { user_id: user.id });
    }

    const handleRefreshData = () => {
      queryClient.invalidateQueries({ queryKey: ['leads'] });
      queryClient.refetchQueries({ queryKey: ['leads'] });
      queryClient.invalidateQueries({ queryKey: ['users'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard-analytics'] });
      queryClient.invalidateQueries({ queryKey: ['attendant-performance'] });
      refetchLeads();
      refetchUsers();
    };

    const handleUserStatusUpdated = (data: { user_id: string; status: string }) => {
      if (user && data.user_id === user.id) {
        setCurrentUserStatus(data.status);
      }
      queryClient.setQueryData<User[]>(['users'], (oldUsers) => {
        if (!oldUsers) return oldUsers;
        return oldUsers.map((u) => (u.id === data.user_id ? { ...u, status: data.status as any } : u));
      });
      queryClient.invalidateQueries({ queryKey: ['users'] });
      refetchUsers();
    };

    socket.on('leads:updated', handleRefreshData);
    socket.on('lead:assigned', handleRefreshData);
    socket.on('lead:timeout_removed', handleRefreshData);
    socket.on('lead:reassigned', handleRefreshData);
    socket.on('user:status_updated', handleUserStatusUpdated);

    return () => {
      socket.off('leads:updated', handleRefreshData);
      socket.off('lead:assigned', handleRefreshData);
      socket.off('lead:timeout_removed', handleRefreshData);
      socket.off('lead:reassigned', handleRefreshData);
      socket.off('user:status_updated', handleUserStatusUpdated);
    };
  }, [socket, user?.id, queryClient, refetchLeads, refetchUsers]);

  // Keep open modal lead details synced with latest WebSocket / Query updates
  useEffect(() => {
    if (leadsData?.items) {
      if (selectedDetailsLead) {
        const updated = leadsData.items.find((l: Lead) => l.id === selectedDetailsLead.id);
        if (updated) setSelectedDetailsLead(updated);
      }
      if (selectedTabulateLead) {
        const updated = leadsData.items.find((l: Lead) => l.id === selectedTabulateLead.id);
        if (updated) setSelectedTabulateLead(updated);
      }
    }
  }, [leadsData]);



  const handleStatusChange = async (newStatus: string) => {
    setCurrentUserStatus(newStatus);
    if (user) {
      try {
        await updateUserStatus(user.id, newStatus);
        queryClient.invalidateQueries({ queryKey: ['users'] });
      } catch (e) {
        console.error(e);
      }
    }
  };

  const handleReassignSingle = async (leadId: string, attendantId: string) => {
    try {
      await reassignLead(leadId, attendantId);
      refetchLeads();
    } catch (e) {
      console.error(e);
    }
  };

  const handleBulkReassign = async (leadIds: string[], attendantId: string) => {
    try {
      await bulkReassignLeads(leadIds, attendantId);
      refetchLeads();
    } catch (e) {
      console.error(e);
    }
  };

  if (isAuthLoading || !user) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center text-xs text-slate-400">
        Carregando sessão do CRM...
      </div>
    );
  }

  const leads = leadsData?.items || [];
  const total = leadsData?.total || 0;
  const pages = leadsData?.pages || 1;

  // Compute KPI metrics dynamically
  const activeLeads = leads.filter((l) => l.status === 'assigned' || l.status === 'in_progress');
  const convertedLeadsList = leads.filter((l) => l.status === 'converted');
  const lostLeadsList = leads.filter(
    (l) => l.status === 'lost' || l.disposition?.category?.toLowerCase().includes('perda')
  );
  const assignedLeadsCount = activeLeads.length;
  const convertedLeadsCount = convertedLeadsList.length;
  const lostLeadsCount = lostLeadsList.length;

  const totalValorLiberado = leads.reduce((sum, l) => sum + (l.valor_liberado || 0), 0);
  const valorLiberadoAtivos = activeLeads.reduce((sum, l) => sum + (l.valor_liberado || 0), 0);
  const valorLiberadoConvertidos = convertedLeadsList.reduce((sum, l) => sum + (l.valor_liberado || 0), 0);
  const valorLiberadoPerdidos = lostLeadsList.reduce((sum, l) => sum + (l.valor_liberado || 0), 0);

  const handleRevealLead = async (lead: Lead) => {
    if (lead.is_revealed) return;
    try {
      await revealLead(lead.id);
      refetchLeads();
    } catch (err) {
      console.error('Erro ao revelar lead:', err);
    }
  };

  const handleClaimLead = async (leadId: string) => {
    try {
      await claimLead(leadId);
      queryClient.invalidateQueries({ queryKey: ['leads'] });
      refetchLeads();
    } catch (err: any) {
      alert(err.message || 'Erro ao pegar lead do balde');
    }
  };

  return (
    <div className="min-h-screen bg-slate-50/50 pb-12">
      {/* Header */}
      <Header
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        currentUserStatus={currentUserStatus}
        onStatusChange={handleStatusChange}
        channels={availableChannels}
        selectedChannelCode={effectiveChannelFilter}
        onSelectChannel={(chCode) => {
          setChannelFilter(chCode);
          setActiveTab('leads');
          setPage(1);
        }}
      />

      {/* Main Body */}
      <main className="w-full max-w-full mx-auto px-2 sm:px-3 py-6">
        {/* Render Settings Page if activeTab is 'settings' and user is Admin */}
        {activeTab === 'settings' && isAdmin ? (
          <SettingsPage />
        ) : activeTab === 'users' && (isAdmin || isSupervisor) ? (
          <UserManagement users={users} onRefresh={refetchUsers} />
        ) : activeTab === 'simulations' && (user?.can_access_simulations || isAdmin) ? (
          <SimulationsManagement />
        ) : activeTab === 'logs' && isAdmin ? (
          <LogsModule
            channels={availableChannels}
            users={users}
            initialChannelCode={effectiveChannelFilter}
          />
        ) : (
          <>
            {/* Dashboard Global Filter Bar when on overview */}
            {activeTab === 'overview' && (
              <div className="bg-white rounded-2xl p-4 border border-slate-100 shadow-sm mb-6 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
                <div className="flex items-center gap-2.5">
                  <div className="w-9 h-9 rounded-xl bg-brand-50 text-brand-600 flex items-center justify-center">
                    <BarChart3 className="w-5 h-5" />
                  </div>
                  <div>
                    <h2 className="text-sm font-bold text-slate-900">
                      Dashboard Analítica de Leads & SLA
                    </h2>
                    <p className="text-xs text-slate-400">
                      Filtre por período no calendário, unidade ou canal para análises detalhadas
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2.5">
                  <DateRangePicker
                    value={dashboardDateRange}
                    onChange={setDashboardDateRange}
                  />

                  {availableUnits.length > 0 && (isAdmin || user?.role === 'manager') && (
                    <div className="flex items-center gap-1.5 bg-white border border-slate-200 rounded-xl px-3 py-2 text-xs shadow-sm">
                      <Building2 className="w-3.5 h-3.5 text-brand-600 shrink-0" />
                      <select
                        value={dashboardUnitFilter}
                        onChange={(e) => setDashboardUnitFilter(e.target.value)}
                        className="bg-transparent font-semibold text-slate-700 focus:outline-none cursor-pointer"
                      >
                        <option value="all">Todas as Unidades</option>
                        {availableUnits.map((u) => (
                          <option key={u.id} value={u.id}>
                            {u.name}
                          </option>
                        ))}
                      </select>
                    </div>
                  )}

                  {availableChannels.length > 0 && (
                    <div className="flex items-center gap-1.5 bg-white border border-slate-200 rounded-xl px-3 py-2 text-xs shadow-sm">
                      <Share2 className="w-3.5 h-3.5 text-brand-600 shrink-0" />
                      <select
                        value={dashboardChannelFilter}
                        onChange={(e) => setDashboardChannelFilter(e.target.value)}
                        className="bg-transparent font-semibold text-slate-700 focus:outline-none cursor-pointer"
                      >
                        <option value="all">Todos os Canais</option>
                        {availableChannels.map((ch) => (
                          <option key={ch.id} value={ch.code}>
                            {ch.name}
                          </option>
                        ))}
                      </select>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* KPI Summary Cards */}
            {activeTab === 'overview' && analyticsData?.summary ? (
              <KpiCards
                totalLeads={analyticsData.summary.total_leads}
                assignedLeads={analyticsData.summary.active_sla_leads}
                convertedLeads={analyticsData.summary.converted_leads}
                lostLeads={analyticsData.summary.lost_leads}
                totalValorLiberado={analyticsData.summary.total_valor_liberado}
                valorLiberadoAtivos={analyticsData.summary.valor_liberado_ativos}
                valorLiberadoConvertidos={analyticsData.summary.valor_liberado_convertidos}
                valorLiberadoPerdidos={analyticsData.summary.valor_liberado_perdidos}
                prevTotalLeads={analyticsData.summary.prev_total_leads}
                prevConvertedLeads={analyticsData.summary.prev_converted_leads}
                prevLostLeads={analyticsData.summary.prev_lost_leads}
                conversionRate={analyticsData.summary.conversion_rate}
                avgTicket={analyticsData.summary.avg_ticket}
                avgFirstContactMinutes={analyticsData.summary.avg_first_contact_minutes}
                slaComplianceRate={analyticsData.summary.sla_compliance_rate}
                totalSlaBreaches={analyticsData.summary.total_sla_breaches}
                showExtendedMetrics={true}
              />
            ) : (
              <KpiCards
                totalLeads={total}
                assignedLeads={assignedLeadsCount}
                convertedLeads={convertedLeadsCount}
                lostLeads={lostLeadsCount}
                totalValorLiberado={totalValorLiberado}
                valorLiberadoAtivos={valorLiberadoAtivos}
                valorLiberadoConvertidos={valorLiberadoConvertidos}
                valorLiberadoPerdidos={valorLiberadoPerdidos}
              />
            )}

            {/* Role Filter Notice */}
            {user?.role === 'supervisor' && (
              <div className="flex items-center justify-between bg-white rounded-2xl p-3 border border-slate-100 mb-6 text-xs text-slate-600">
                <span className="font-semibold">
                  Visão de Supervisor: Exibindo todos os leads da sua unidade / loja
                </span>
              </div>
            )}

            {/* Dashboard View (Overview): Gráficos + Insights + Ranking de Atendentes */}
            {activeTab === 'overview' ? (
              <>
                <AnalyticsChart
                  data={analyticsData?.timeline}
                  isLoading={isAnalyticsLoading}
                />
                <DashboardInsights
                  analytics={analyticsData}
                  isLoading={isAnalyticsLoading}
                />
                <AttendantPerformanceTable
                  leads={leads}
                  users={users}
                  startDate={dashboardDateRange.startDate}
                  endDate={dashboardDateRange.endDate}
                  unitId={dashboardUnitFilter}
                  channel={dashboardChannelFilter}
                />
              </>
            ) : activeTab === 'analytics' ? (
              <AnalyticsChart
                data={analyticsData?.timeline}
                isLoading={isAnalyticsLoading}
              />
            ) : (
              /* Leads View: Tabela de Gerenciamento de Leads */
              <LeadTable
                leads={leads}
                users={users}
                total={total}
                page={page}
                pages={pages}
                onPageChange={setPage}
                statusFilter={statusFilter}
                onStatusFilterChange={(st) => {
                  setStatusFilter(st);
                  setPage(1);
                }}
                bancoFilter={bancoFilter}
                onBancoFilterChange={(b) => {
                  setBancoFilter(b);
                  setPage(1);
                }}
                tabelaFilter={tabelaFilter}
                onTabelaFilterChange={(t) => {
                  setTabelaFilter(t);
                  setPage(1);
                }}
                dispositionFilter={dispositionFilter}
                onDispositionFilterChange={(d) => {
                  setDispositionFilter(d);
                  setPage(1);
                }}
                channels={availableChannels}
                channelFilter={effectiveChannelFilter}
                onChannelFilterChange={(ch) => {
                  setChannelFilter(ch);
                  setPage(1);
                }}
                dispositions={dispositions}
                units={availableUnits}
                unitFilter={unitFilter}
                onUnitFilterChange={(u) => {
                  setUnitFilter(u);
                  setPage(1);
                }}
                dateRange={leadDateRange}
                onDateRangeChange={(range) => {
                  setLeadDateRange(range);
                  setPage(1);
                }}
                attendantFilter={selectedAttendantFilter}
                onAttendantFilterChange={(attId) => {
                  setSelectedAttendantFilter(attId);
                  setPage(1);
                }}
                searchQuery={searchQuery}
                onSearchChange={(q) => {
                  setSearchQuery(q);
                  setPage(1);
                }}
                onOpenLeadModal={(lead) => setSelectedLead(lead)}
                onOpenDetailsModal={(lead) => setSelectedDetailsLead(lead)}
                onOpenTabulateModal={(lead) => setSelectedTabulateLead(lead)}
                onRevealLead={handleRevealLead}
                onClaimLead={handleClaimLead}
                onReassignSingle={handleReassignSingle}
                onBulkReassign={handleBulkReassign}
              />
            )}
          </>
        )}
      </main>

      {/* Modals */}
      <LeadModal
        lead={selectedLead}
        onClose={() => setSelectedLead(null)}
        onRefresh={refetchLeads}
      />

      <LeadDetailsModal
        lead={selectedDetailsLead}
        isOpen={!!selectedDetailsLead}
        onClose={() => setSelectedDetailsLead(null)}
        onRefresh={refetchLeads}
      />

      <TabulateLeadModal
        lead={selectedTabulateLead}
        isOpen={!!selectedTabulateLead}
        onClose={() => setSelectedTabulateLead(null)}
        onSuccess={refetchLeads}
      />
    </div>
  );
}
