import json
import logging
from pathlib import Path
from sqlalchemy import select, text, or_
from sqlalchemy.orm import selectinload

from app.core.database import engine, Base, AsyncSessionLocal
from app.core.security import get_password_hash
from app.models.user import User
from app.models.unit import Unit
from app.models.disposition import Disposition
from app.models.channel import Channel
from app.models.category import Category
from app.models.calendar import CalendarConfig, Holiday
from app.models.bank import Bank
from app.models.mercantil_agency import MercantilAgency

logger = logging.getLogger(__name__)

INITIAL_BANKS = [
    {"code": "001", "name": "Banco do Brasil S.A."},
    {"code": "033", "name": "Banco Santander (Brasil) S.A."},
    {"code": "104", "name": "Caixa Econômica Federal"},
    {"code": "237", "name": "Banco Bradesco S.A."},
    {"code": "341", "name": "Itaú Unibanco S.A."},
    {"code": "260", "name": "Nu Pagamentos S.A. (Nubank)"},
    {"code": "077", "name": "Banco Inter S.A."},
    {"code": "336", "name": "Banco C6 S.A."},
    {"code": "212", "name": "Banco Original S.A."},
    {"code": "623", "name": "Banco PAN S.A."},
    {"code": "422", "name": "Banco Safra S.A."},
    {"code": "041", "name": "Banco do Estado do Rio Grande do Sul S.A. (Banrisul)"},
    {"code": "070", "name": "Banco de Brasília S.A. (BRB)"},
    {"code": "748", "name": "Banco Cooperativo Sicredi S.A."},
    {"code": "756", "name": "Banco Cooperativo Sicoob S.A."},
    {"code": "655", "name": "Banco Votorantim S.A. (BV)"},
    {"code": "029", "name": "Banco Itaú Consignado S.A."},
    {"code": "633", "name": "Banco Rendimento S.A."},
    {"code": "012", "name": "Banco INBURSA de Investimentos S.A."},
    {"code": "389", "name": "Banco Mercantil do Brasil S.A."},
    {"code": "021", "name": "BANESTES S.A. Banco do Estado do Espírito Santo"},
    {"code": "047", "name": "Banco do Estado de Sergipe S.A. (Banese)"},
    {"code": "037", "name": "Banco do Estado do Pará S.A. (Banpará)"},
    {"code": "208", "name": "Banco BTG Pactual S.A."},
    {"code": "243", "name": "Banco Master S.A."},
    {"code": "654", "name": "Banco Digimais S.A."},
    {"code": "335", "name": "Banco Digio S.A."},
    {"code": "380", "name": "PicPay Bank - Banco Múltiplo S.A."},
    {"code": "290", "name": "PagBank (PagSeguro Internet S.A.)"},
    {"code": "323", "name": "Mercado Pago Instituição de Pagamento LTDA"},
    {"code": "707", "name": "Banco Daycoval S.A."},
    {"code": "626", "name": "Banco Crefisa S.A."},
    {"code": "318", "name": "Banco BMG S.A."},
    {"code": "643", "name": "Banco Pine S.A."},
    {"code": "653", "name": "Banco Indusval S.A."},
]

async def apply_database_migrations_and_schema():
    """Garante a integridade do schema e colunas essenciais."""
    async with engine.begin() as conn:
        # Lock transacional no PostgreSQL para evitar condição de corrida (UniqueViolationError em pg_type)
        # caso múltiplos workers/containers iniciem simultaneamente
        await conn.execute(text("SELECT pg_advisory_xact_lock(74839201);"))

        # Garante a criação de novas tabelas
        await conn.run_sync(Base.metadata.create_all)
        
        # Garante criação da tabela de histórico de cotações
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS simulation_offer_histories (
                id UUID PRIMARY KEY,
                simulation_offer_id UUID NOT NULL REFERENCES simulation_offers(id) ON DELETE CASCADE,
                simulation_lead_id UUID NOT NULL REFERENCES simulation_leads(id) ON DELETE CASCADE,
                action VARCHAR(50) NOT NULL DEFAULT 'created',
                user_id UUID REFERENCES users(id) ON DELETE SET NULL,
                user_name VARCHAR(255),
                custom_fields JSON,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_offer_histories_offer_id ON simulation_offer_histories (simulation_offer_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_offer_histories_lead_id ON simulation_offer_histories (simulation_lead_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_offer_histories_created_at ON simulation_offer_histories (created_at);"))
        await conn.execute(text("ALTER TABLE simulation_offers ADD COLUMN IF NOT EXISTS id_condicao_financiamento VARCHAR(255);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_offers_id_condicao_financiamento ON simulation_offers (id_condicao_financiamento);"))
        
        # Colunas e migrações leves de compatibilidade
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS hashed_password VARCHAR(255) DEFAULT '';"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS cpf VARCHAR(14);"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS unit_id UUID REFERENCES units(id) ON DELETE SET NULL;"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS last_assigned_at TIMESTAMPTZ;"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS last_action_at TIMESTAMPTZ;"))
        await conn.execute(text("UPDATE users SET last_action_at = NOW() WHERE last_action_at IS NULL AND status != 'offline';"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_users_last_action_at ON users (last_action_at);"))
        await conn.execute(text("DROP TABLE IF EXISTS user_action_logs;"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS is_active BOOLEAN DEFAULT TRUE;"))
        await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS can_access_simulations BOOLEAN DEFAULT FALSE;"))
        await conn.execute(text("ALTER TABLE unit_channels ADD COLUMN IF NOT EXISTS is_distribution_paused BOOLEAN NOT NULL DEFAULT FALSE;"))
        await conn.execute(text("ALTER TABLE unit_channels ADD COLUMN IF NOT EXISTS paused_at TIMESTAMPTZ;"))
        await conn.execute(text("ALTER TABLE unit_channels ADD COLUMN IF NOT EXISTS paused_by_id UUID REFERENCES users(id) ON DELETE SET NULL;"))
        
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS cpf VARCHAR(14);"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS verified_cpf VARCHAR(14);"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS proposal_number VARCHAR(100);"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS notes TEXT;"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS channel_code VARCHAR(50);"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS email VARCHAR(255);"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS meta_lead_id VARCHAR(255);"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS campaign_name VARCHAR(255);"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS product_name VARCHAR(255);"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS prazo INTEGER;"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS margem DOUBLE PRECISION;"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS valor_liberado DOUBLE PRECISION;"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS valor_parcela DOUBLE PRECISION;"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS banco VARCHAR(100);"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS tabela VARCHAR(100);"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS is_simulation BOOLEAN DEFAULT FALSE;"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS simulation_status VARCHAR(50) DEFAULT 'pending';"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS webhook_sent_at TIMESTAMPTZ;"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_leads_is_simulation ON leads(is_simulation);"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS disposition_id UUID REFERENCES dispositions(id) ON DELETE SET NULL;"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS dispositioned_at TIMESTAMPTZ;"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS disposition_timeout_at TIMESTAMPTZ;"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS is_revealed BOOLEAN DEFAULT FALSE;"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS revealed_at TIMESTAMPTZ;"))
        
        await conn.execute(text("ALTER TABLE lead_assignments ADD COLUMN IF NOT EXISTS disposition_name VARCHAR(255);"))
        await conn.execute(text("ALTER TABLE lead_assignments ADD COLUMN IF NOT EXISTS disposition_notes TEXT;"))
        await conn.execute(text("ALTER TABLE dispositions ALTER COLUMN timeout_minutes TYPE FLOAT USING timeout_minutes::double precision;"))
        await conn.execute(text("ALTER TABLE dispositions ADD COLUMN IF NOT EXISTS is_default_on_reveal BOOLEAN DEFAULT FALSE;"))
        
        await conn.execute(text("ALTER TABLE lead_assignments DROP CONSTRAINT IF EXISTS lead_assignments_lead_id_fkey;"))
        await conn.execute(text("ALTER TABLE sla_breaches DROP CONSTRAINT IF EXISTS sla_breaches_lead_id_fkey;"))
        await conn.execute(text("ALTER TABLE lead_tabulations DROP CONSTRAINT IF EXISTS lead_tabulations_lead_id_fkey;"))

        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS user_units (
                user_id UUID REFERENCES users(id) ON DELETE CASCADE,
                unit_id UUID REFERENCES units(id) ON DELETE CASCADE,
                PRIMARY KEY (user_id, unit_id)
            );
        """))

        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS channel_dispositions (
                channel_id UUID REFERENCES channels(id) ON DELETE CASCADE,
                disposition_id UUID REFERENCES dispositions(id) ON DELETE CASCADE,
                PRIMARY KEY (channel_id, disposition_id)
            );
        """))

        await conn.execute(text("ALTER TABLE channels ADD COLUMN IF NOT EXISTS allowed_fields JSON;"))
        await conn.execute(text("ALTER TABLE leads ADD COLUMN IF NOT EXISTS custom_fields JSON;"))
        await conn.execute(text("ALTER TABLE bucket_leads ADD COLUMN IF NOT EXISTS custom_fields JSON;"))

        # Índices de performance para consultas frequentes (listagem de leads, balde, round-robin, SLA e histórico)
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_leads_status ON leads (status);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_leads_current_attendant_id ON leads (current_attendant_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_leads_unit_id ON leads (unit_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_leads_disposition_id ON leads (disposition_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_leads_disposition_timeout_at ON leads (disposition_timeout_at) WHERE disposition_timeout_at IS NOT NULL;"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_leads_created_at_desc ON leads (created_at DESC);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_leads_channel_lower ON leads (lower(trim(channel_code)));"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_leads_attendant_status ON leads (current_attendant_id, status);"))

        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_bucket_leads_unit_id ON bucket_leads (unit_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_bucket_leads_created_at_desc ON bucket_leads (created_at DESC);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_bucket_leads_channel_lower ON bucket_leads (lower(trim(channel_code)));"))

        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_users_unit_id ON users (unit_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_users_round_robin ON users (role, is_active, status, unit_id);"))

        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_assignments_lead_id ON lead_assignments (lead_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_assignments_attendant_id ON lead_assignments (attendant_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_assignments_active ON lead_assignments (lead_id, attendant_id, status);"))

        # Tabela e índices dedicados para simulações (isolados de tabulações e SLA)
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS simulation_leads (
                id UUID PRIMARY KEY,
                name VARCHAR(255) NOT NULL DEFAULT 'Aguardando simulação...',
                phone VARCHAR(50) DEFAULT '',
                cpf VARCHAR(14),
                proposta_prospect_id VARCHAR(255),
                notes TEXT,
                custom_fields JSON DEFAULT '{}'::json,
                simulation_status VARCHAR(50) NOT NULL DEFAULT 'pending',
                status VARCHAR(50) NOT NULL DEFAULT 'assigned',
                current_attendant_id UUID REFERENCES users(id) ON DELETE SET NULL,
                unit_id UUID REFERENCES units(id) ON DELETE SET NULL,
                webhook_sent_at TIMESTAMPTZ,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ DEFAULT NOW()
            );
        """))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_leads_cpf ON simulation_leads (cpf);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_leads_phone ON simulation_leads (phone);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_leads_status ON simulation_leads (simulation_status);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_leads_attendant ON simulation_leads (current_attendant_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_leads_attendant_status ON simulation_leads (current_attendant_id, simulation_status);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_leads_unit ON simulation_leads (unit_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_leads_created_at ON simulation_leads (created_at DESC);"))
        await conn.execute(text("ALTER TABLE simulation_leads ADD COLUMN IF NOT EXISTS proposta_prospect_id VARCHAR(255);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_leads_proposta_prospect_id ON simulation_leads (proposta_prospect_id);"))
        await conn.execute(text("ALTER TABLE simulation_leads ADD COLUMN IF NOT EXISTS notes TEXT;"))
        await conn.execute(text("ALTER TABLE simulation_leads DROP COLUMN IF EXISTS verified_cpf;"))
        await conn.execute(text("ALTER TABLE simulation_leads DROP COLUMN IF EXISTS banco;"))
        await conn.execute(text("ALTER TABLE simulation_leads DROP COLUMN IF EXISTS tabela;"))

        # Migrar registros legados de simulações que estavam na tabela leads
        await conn.execute(text("""
            INSERT INTO simulation_leads (
                id, name, phone, cpf,
                notes, custom_fields, simulation_status, status, current_attendant_id,
                unit_id, webhook_sent_at, created_at, updated_at
            )
            SELECT
                id, name, phone, cpf,
                notes, custom_fields, COALESCE(simulation_status, 'pending'), status, current_attendant_id,
                unit_id, webhook_sent_at, created_at, NOW()
            FROM leads
            WHERE is_simulation = TRUE
            ON CONFLICT (id) DO NOTHING;
        """))
        await conn.execute(text("DELETE FROM leads WHERE is_simulation = TRUE;"))

        # Tabela e índices para produtos de simulação (1:N com simulation_leads)
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS simulation_products (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                simulation_lead_id UUID NOT NULL REFERENCES simulation_leads(id) ON DELETE CASCADE,
                produto_id VARCHAR(255) NOT NULL,
                nome_produto VARCHAR(255),
                prazo_maximo INTEGER,
                valor_bruto_maximo DOUBLE PRECISION,
                valor_liberado_maximo DOUBLE PRECISION,
                valor_parcela_maximo DOUBLE PRECISION,
                numero_beneficio VARCHAR(50),
                especie_beneficio VARCHAR(50),
                observacao TEXT,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ DEFAULT NOW(),
                CONSTRAINT uq_simulation_products_lead_produto UNIQUE (simulation_lead_id, produto_id)
            );
        """))
        await conn.execute(text("ALTER TABLE simulation_products ADD COLUMN IF NOT EXISTS numero_beneficio VARCHAR(50);"))
        await conn.execute(text("ALTER TABLE simulation_products ADD COLUMN IF NOT EXISTS especie_beneficio VARCHAR(50);"))
        await conn.execute(text("ALTER TABLE simulation_products ADD COLUMN IF NOT EXISTS observacao TEXT;"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_products_lead ON simulation_products (simulation_lead_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_products_produto_id ON simulation_products (produto_id);"))

        # Tabela e índices para o histórico de propostas/simulações (1:N com simulation_leads / simulation_products)
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS simulation_offers (
                id UUID PRIMARY KEY,
                simulation_lead_id UUID NOT NULL REFERENCES simulation_leads(id) ON DELETE CASCADE,
                simulation_product_id UUID REFERENCES simulation_products(id) ON DELETE CASCADE,
                attendant_id UUID REFERENCES users(id) ON DELETE SET NULL,
                valor_bruto DOUBLE PRECISION,
                valor_liberado DOUBLE PRECISION,
                parcela INTEGER,
                valor_parcela DOUBLE PRECISION,
                taxa_juros DOUBLE PRECISION,
                status VARCHAR(50) NOT NULL DEFAULT 'pending',
                custom_fields JSON DEFAULT '{}'::json,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ DEFAULT NOW()
            );
        """))
        await conn.execute(text("ALTER TABLE simulation_offers ADD COLUMN IF NOT EXISTS simulation_product_id UUID REFERENCES simulation_products(id) ON DELETE CASCADE;"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_offers_lead ON simulation_offers (simulation_lead_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_offers_product ON simulation_offers (simulation_product_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_offers_lead_created ON simulation_offers (simulation_lead_id, created_at DESC);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_offers_attendant ON simulation_offers (attendant_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_offers_status ON simulation_offers (status);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_offers_created_at ON simulation_offers (created_at DESC);"))
        await conn.execute(text("ALTER TABLE simulation_offers DROP COLUMN IF EXISTS banco;"))
        await conn.execute(text("ALTER TABLE simulation_offers DROP COLUMN IF EXISTS tabela;"))

        # Migrar leads legados que possuem produto_id ou limites diretamente em simulation_leads para simulation_products
        # e remover as colunas duplicadas de simulation_leads
        await conn.execute(text("""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name = 'simulation_leads' AND column_name = 'produto_id') THEN
                    INSERT INTO simulation_products (
                        id, simulation_lead_id, produto_id, nome_produto,
                        prazo_maximo, valor_bruto_maximo, valor_liberado_maximo, valor_parcela_maximo,
                        created_at, updated_at
                    )
                    SELECT
                        gen_random_uuid(),
                        id,
                        COALESCE(NULLIF(TRIM(produto_id), ''), 'default'),
                        nome_produto,
                        prazo_maximo,
                        valor_bruto_maximo,
                        valor_liberado_maximo,
                        valor_parcela_maximo,
                        created_at,
                        NOW()
                    FROM simulation_leads
                    WHERE (
                        produto_id IS NOT NULL
                        OR nome_produto IS NOT NULL
                        OR prazo_maximo IS NOT NULL
                        OR valor_bruto_maximo IS NOT NULL
                        OR valor_liberado_maximo IS NOT NULL
                        OR valor_parcela_maximo IS NOT NULL
                    )
                    AND NOT EXISTS (
                        SELECT 1 FROM simulation_products WHERE simulation_products.simulation_lead_id = simulation_leads.id
                    )
                    ON CONFLICT (simulation_lead_id, produto_id) DO NOTHING;

                    ALTER TABLE simulation_leads DROP COLUMN IF EXISTS prazo_maximo;
                    ALTER TABLE simulation_leads DROP COLUMN IF EXISTS valor_bruto_maximo;
                    ALTER TABLE simulation_leads DROP COLUMN IF EXISTS valor_liberado_maximo;
                    ALTER TABLE simulation_leads DROP COLUMN IF EXISTS valor_parcela_maximo;
                    ALTER TABLE simulation_leads DROP COLUMN IF EXISTS produto_id;
                    ALTER TABLE simulation_leads DROP COLUMN IF EXISTS nome_produto;
                END IF;
            END $$;
        """))

        # Vincular cotações legadas sem simulation_product_id ao primeiro produto do respectivo lead
        await conn.execute(text("""
            UPDATE simulation_offers so
            SET simulation_product_id = (
                SELECT sp.id
                FROM simulation_products sp
                WHERE sp.simulation_lead_id = so.simulation_lead_id
                ORDER BY sp.created_at ASC
                LIMIT 1
            )
            WHERE so.simulation_product_id IS NULL
              AND EXISTS (
                  SELECT 1 FROM simulation_products sp WHERE sp.simulation_lead_id = so.simulation_lead_id
              );
        """))

        # Tabela e índices para dados cadastrais do cliente da simulação (1:1 com simulation_leads)
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS simulation_lead_data (
                id UUID PRIMARY KEY,
                simulation_lead_id UUID NOT NULL UNIQUE REFERENCES simulation_leads(id) ON DELETE CASCADE,
                data_nascimento VARCHAR(50),
                sexo VARCHAR(50),
                estado_civil VARCHAR(50),
                nome_mae VARCHAR(255),
                numero_referencial_ipc BIGINT,
                valor_renda DOUBLE PRECISION,
                cep VARCHAR(20),
                tipo_logradouro VARCHAR(50),
                logradouro VARCHAR(255),
                numero VARCHAR(50),
                bairro VARCHAR(100),
                cidade VARCHAR(100),
                uf VARCHAR(10),
                ddd_celular VARCHAR(10),
                numero_celular VARCHAR(30),
                email VARCHAR(255),
                tipo_documento VARCHAR(50),
                numero_documento VARCHAR(50),
                orgao_emissor VARCHAR(50),
                uf_orgao_emissor VARCHAR(10),
                data_emissao VARCHAR(50),
                raw_data JSON DEFAULT '{}'::json,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ DEFAULT NOW()
            );
        """))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_simulation_lead_data_lead ON simulation_lead_data (simulation_lead_id);"))

        # Tabela e índices para instituições bancárias
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS banks (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                code VARCHAR(20) NOT NULL UNIQUE,
                name VARCHAR(255) NOT NULL,
                is_active BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_banks_code ON banks (code);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_banks_name ON banks (name);"))

        # Colunas de dados bancários em simulation_lead_data
        await conn.execute(text("ALTER TABLE simulation_lead_data ADD COLUMN IF NOT EXISTS banco_numero VARCHAR(20);"))
        await conn.execute(text("ALTER TABLE simulation_lead_data ADD COLUMN IF NOT EXISTS banco_nome VARCHAR(100);"))
        await conn.execute(text("ALTER TABLE simulation_lead_data ADD COLUMN IF NOT EXISTS agencia VARCHAR(20);"))
        await conn.execute(text("ALTER TABLE simulation_lead_data ADD COLUMN IF NOT EXISTS conta VARCHAR(30);"))
        await conn.execute(text("ALTER TABLE simulation_lead_data ADD COLUMN IF NOT EXISTS conta_digito VARCHAR(10);"))
        await conn.execute(text("ALTER TABLE simulation_lead_data ADD COLUMN IF NOT EXISTS agencia_mercantil VARCHAR(100);"))

        # Tabela e índices para agências do Banco Mercantil
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS mercantil_agencies (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                numero_agencia VARCHAR(20) NOT NULL UNIQUE,
                nome_agencia VARCHAR(255) NOT NULL,
                endereco VARCHAR(255),
                bairro VARCHAR(120),
                cidade VARCHAR(120),
                uf VARCHAR(10),
                is_active BOOLEAN NOT NULL DEFAULT TRUE,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_mercantil_agencies_numero ON mercantil_agencies (numero_agencia);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_mercantil_agencies_nome ON mercantil_agencies (nome_agencia);"))

        # Migrar dados legados de simulações existentes em simulation_products/simulation_leads para simulation_offers
        await conn.execute(text("""
            INSERT INTO simulation_offers (
                id, simulation_lead_id, simulation_product_id, attendant_id, valor_liberado, parcela, valor_parcela,
                status, custom_fields, created_at, updated_at
            )
            SELECT
                gen_random_uuid(), sl.id, sp.id, sl.current_attendant_id, sp.valor_liberado_maximo, sp.prazo_maximo, sp.valor_parcela_maximo,
                COALESCE(sl.simulation_status, 'pending'), COALESCE(sl.custom_fields, '{}'::json), sl.created_at, NOW()
            FROM simulation_leads sl
            JOIN simulation_products sp ON sp.simulation_lead_id = sl.id
            WHERE (sp.valor_liberado_maximo IS NOT NULL OR sp.prazo_maximo IS NOT NULL OR sl.simulation_status = 'completed')
              AND NOT EXISTS (
                  SELECT 1 FROM simulation_offers WHERE simulation_offers.simulation_lead_id = sl.id
              );
        """))


        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_tabulations_lead_id ON lead_tabulations (lead_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_tabulations_attendant_id ON lead_tabulations (attendant_id);"))

        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_sla_breaches_lead_id ON sla_breaches (lead_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_sla_breaches_attendant_id ON sla_breaches (attendant_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_sla_breaches_unit_id ON sla_breaches (unit_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_sla_breaches_breached_at_desc ON sla_breaches (breached_at DESC);"))

        # Tabela unificada de linha do tempo e auditoria (Lead Timeline Events)
        await conn.execute(text("""
            CREATE TABLE IF NOT EXISTS lead_events (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                lead_id UUID NOT NULL,
                event_type VARCHAR(50) NOT NULL,
                attendant_id UUID REFERENCES users(id) ON DELETE SET NULL,
                attendant_name VARCHAR(255),
                title VARCHAR(255) NOT NULL,
                description TEXT,
                event_metadata JSON DEFAULT '{}'::json,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_events_lead_id ON lead_events (lead_id);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_events_created_at ON lead_events (created_at ASC);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_events_event_type ON lead_events (event_type);"))
        await conn.execute(text("CREATE INDEX IF NOT EXISTS ix_lead_events_attendant_id ON lead_events (attendant_id);"))

        # Backfill idempotente de eventos legados
        # 1. Criação dos leads atuais
        await conn.execute(text("""
            INSERT INTO lead_events (id, lead_id, event_type, title, description, created_at)
            SELECT gen_random_uuid(), l.id, 'lead_created', 
                   CONCAT('Lead recebido via canal ', COALESCE(l.channel_code, 'Geral')),
                   l.notes, l.created_at
            FROM leads l
            WHERE NOT EXISTS (
                SELECT 1 FROM lead_events le WHERE le.lead_id = l.id AND le.event_type = 'lead_created'
            );
        """))
        # 2. Criação dos leads no balde
        await conn.execute(text("""
            INSERT INTO lead_events (id, lead_id, event_type, title, description, created_at)
            SELECT gen_random_uuid(), bl.id, 'lead_created', 
                   CONCAT('Lead recebido via canal ', COALESCE(bl.channel_code, 'Geral')),
                   bl.notes, bl.created_at
            FROM bucket_leads bl
            WHERE NOT EXISTS (
                SELECT 1 FROM lead_events le WHERE le.lead_id = bl.id AND le.event_type = 'lead_created'
            );
        """))
        # 3. Tabulações existentes
        await conn.execute(text("""
            INSERT INTO lead_events (id, lead_id, event_type, attendant_id, attendant_name, title, description, created_at)
            SELECT gen_random_uuid(), lt.lead_id, 'tabulated', lt.attendant_id, u.name,
                   CONCAT('Tabulação: ', lt.disposition_name), lt.disposition_notes, lt.created_at
            FROM lead_tabulations lt
            LEFT JOIN users u ON u.id = lt.attendant_id
            WHERE NOT EXISTS (
                SELECT 1 FROM lead_events le WHERE le.lead_id = lt.lead_id AND le.event_type = 'tabulated' AND le.created_at = lt.created_at
            );
        """))
        # 4. Estouros de SLA existentes
        await conn.execute(text("""
            INSERT INTO lead_events (id, lead_id, event_type, attendant_id, attendant_name, title, description, created_at)
            SELECT gen_random_uuid(), sb.lead_id, 'sla_breached', sb.attendant_id, u.name,
                   CASE 
                       WHEN sb.breach_type = 'first_contact_timeout' THEN 'Estouro de SLA de Primeiro Contato'
                       ELSE 'Estouro de SLA de Tabulação'
                   END,
                   CONCAT('Lead expirou SLA e foi movido para o Balde. Ação: ', sb.action_taken),
                   sb.breached_at
            FROM sla_breaches sb
            LEFT JOIN users u ON u.id = sb.attendant_id
            WHERE NOT EXISTS (
                SELECT 1 FROM lead_events le WHERE le.lead_id = sb.lead_id AND le.event_type = 'sla_breached' AND le.created_at = sb.breached_at
            );
        """))
        # 5. Atribuições existentes
        await conn.execute(text("""
            INSERT INTO lead_events (id, lead_id, event_type, attendant_id, attendant_name, title, description, created_at)
            SELECT gen_random_uuid(), la.lead_id, 'assigned', la.attendant_id, u.name,
                   CONCAT('Atribuído ao atendente ', COALESCE(u.name, 'Atendente')),
                   CASE 
                       WHEN la.status = 'expired_timeout' THEN 'Atribuição expirada por timeout'
                       WHEN la.status = 'manually_reassigned' THEN 'Atribuição reatribuída manualmente'
                       ELSE 'Atribuição inicial de atendimento'
                   END,
                   la.assigned_at
            FROM lead_assignments la
            LEFT JOIN users u ON u.id = la.attendant_id
            WHERE NOT EXISTS (
                SELECT 1 FROM lead_events le WHERE le.lead_id = la.lead_id AND le.event_type = 'assigned' AND le.created_at = la.assigned_at
            );
        """))


async def seed_initial_data():
    """Inicializa tabelas e insere dados padrão demonstrativos se não existirem."""
    await apply_database_migrations_and_schema()

    async with AsyncSessionLocal() as session:
        # Seed das Unidades
        units_res = await session.execute(select(Unit))
        existing_units = units_res.scalars().all()
        unit_map = {}

        if not existing_units:
            logger.info("Nenhuma unidade encontrada. Criando 3 Unidades Padrão...")
            units = [
                Unit(name="Unidade 1 - São Paulo", code="U1"),
                Unit(name="Unidade 2 - Rio de Janeiro", code="U2"),
                Unit(name="Unidade 3 - Belo Horizonte", code="U3"),
            ]
            session.add_all(units)
            await session.commit()
            for u in units:
                await session.refresh(u)
                unit_map[u.code] = u
        else:
            for u in existing_units:
                unit_map[u.code] = u

        # Seed dos Usuários
        result = await session.execute(select(User))
        existing_users = result.scalars().all()
        default_password = get_password_hash("senha123")
        
        if not existing_users:
            logger.info("Nenhum usuário encontrado. Criando contas por unidade (senha: senha123)...")
            demo_users = [
                User(
                    name="PMG Admin",
                    email="admin@grupopmg.com",
                    cpf="111.111.111-11",
                    hashed_password=default_password,
                    role="admin",
                    status="online",
                    max_simultaneous_leads=20,
                    unit_id=None
                ),
                User(
                    name="[TESTE] Marcos",
                    email="supervisor@teste.com",
                    cpf="333.333.333-33",
                    hashed_password=default_password,
                    role="supervisor",
                    status="offline",
                    max_simultaneous_leads=15,
                    unit_id=unit_map.get("U1").id if unit_map.get("U1") else None
                ),
                User(
                    name="[TESTE] Ana",
                    email="ana.silva@teste.com",
                    cpf="444.444.444-44",
                    hashed_password=default_password,
                    role="attendant",
                    status="online",
                    max_simultaneous_leads=10,
                    unit_id=unit_map.get("U1").id if unit_map.get("U1") else None
                ),
                User(
                    name="[TESTE] Bruno",
                    email="bruno.costa@teste.com",
                    cpf="555.555.555-55",
                    hashed_password=default_password,
                    role="attendant",
                    status="online",
                    max_simultaneous_leads=10,
                    unit_id=unit_map.get("U2").id if unit_map.get("U2") else None
                ),
                User(
                    name="[TESTE] Carlos",
                    email="carlos.oliveira@teste.com",
                    cpf="666.666.666-66",
                    hashed_password=default_password,
                    role="attendant",
                    status="online",
                    max_simultaneous_leads=10,
                    unit_id=unit_map.get("U3").id if unit_map.get("U3") else None
                ),
                User(
                    name="[TESTE] Daniela",
                    email="daniela.santos@teste.com",
                    cpf="777.777.777-77",
                    hashed_password=default_password,
                    role="attendant",
                    status="online",
                    max_simultaneous_leads=10,
                    unit_id=unit_map.get("U1").id if unit_map.get("U1") else None
                ),
                User(
                    name="[TESTE] Eduardo",
                    email="eduardo.lima@teste.com",
                    cpf="888.888.888-88",
                    hashed_password=default_password,
                    role="attendant",
                    status="online",
                    max_simultaneous_leads=10,
                    unit_id=unit_map.get("U2").id if unit_map.get("U2") else None
                ),
            ]
            session.add_all(demo_users)
            await session.commit()
            logger.info("Usuários de demonstração por unidade criados com sucesso!")
        else:
            u_list = list(unit_map.values())
            clean_names = {
                "admin@grupopmg.com": "PMG Admin",
                "admin@teste.com": "PMG Admin",
                "supervisor@teste.com": "[TESTE] Marcos",
                "ana.silva@teste.com": "[TESTE] Ana",
                "bruno.costa@teste.com": "[TESTE] Bruno",
                "carlos.oliveira@teste.com": "[TESTE] Carlos",
                "daniela.santos@teste.com": "[TESTE] Daniela",
                "eduardo.lima@teste.com": "[TESTE] Eduardo",
                "gerente.regional@teste.com": "[TESTE] Roberto",
            }
            demo_cpfs = {
                "admin@grupopmg.com": "111.111.111-11",
                "admin@teste.com": "111.111.111-11",
                "supervisor@teste.com": "333.333.333-33",
                "ana.silva@teste.com": "444.444.444-44",
                "bruno.costa@teste.com": "555.555.555-55",
                "carlos.oliveira@teste.com": "666.666.666-66",
                "daniela.santos@teste.com": "777.777.777-77",
                "eduardo.lima@teste.com": "888.888.888-88",
                "gerente.regional@teste.com": "222.222.222-22",
            }
            existing_cpfs = {u.cpf for u in existing_users if u.cpf}
            for idx, user in enumerate(existing_users):
                if user.email in clean_names:
                    user.name = clean_names[user.email]
                if user.email in demo_cpfs and not user.cpf:
                    target_cpf = demo_cpfs[user.email]
                    if target_cpf not in existing_cpfs:
                        user.cpf = target_cpf
                        existing_cpfs.add(target_cpf)
                if not user.hashed_password:
                    user.hashed_password = default_password
                if user.role not in ["admin", "manager"] and not user.unit_id and u_list:
                    user.unit_id = u_list[idx % len(u_list)].id
            await session.commit()

        # Garante a existência da conta de Gerente de demonstração com múltiplas unidades
        manager_check = await session.execute(
            select(User).options(selectinload(User.managed_units)).where(
                or_(
                    User.email == "gerente.regional@teste.com",
                    User.cpf == "222.222.222-22"
                )
            )
        )
        manager_user = manager_check.scalars().first()
        u1 = unit_map.get("U1")
        u2 = unit_map.get("U2")
        managed = [u for u in [u1, u2] if u is not None]
        if not manager_user:
            manager_user = User(
                name="[TESTE] Roberto",
                email="gerente.regional@teste.com",
                cpf="222.222.222-22",
                hashed_password=default_password,
                role="manager",
                status="online",
                max_simultaneous_leads=20,
                unit_id=None,
                managed_units=managed
            )
            session.add(manager_user)
            await session.commit()
        else:
            manager_user.name = "[TESTE] Roberto"
            manager_user.email = "gerente.regional@teste.com"
            manager_user.cpf = "222.222.222-22"
            manager_user.role = "manager"
            if not manager_user.managed_units and managed:
                manager_user.managed_units = managed
            await session.commit()

        # Seed de Tabulações Padrão
        disp_res = await session.execute(select(Disposition))
        existing_dispositions = disp_res.scalars().all()
        if not existing_dispositions:
            logger.info("Nenhuma tabulação encontrada. Criando tabulações padrão...")
            default_dispositions = [
                Disposition(name="Primeiro Contato", category="Sem Tabulação", has_timeout=True, timeout_minutes=15),
                Disposition(name="Vendido", category="Venda", has_timeout=False, timeout_minutes=None),
                Disposition(name="Em Contato", category="Negociação", has_timeout=True, timeout_minutes=120, is_default_on_reveal=True),
                Disposition(name="Formalização", category="Negociação", has_timeout=True, timeout_minutes=240),
                Disposition(name="Reapresentação", category="Negociação", has_timeout=True, timeout_minutes=1440),
            ]
            session.add_all(default_dispositions)
            await session.commit()
            logger.info("Tabulações padrão criadas com sucesso!")
        else:
            reveal_check = await session.execute(
                select(Disposition).where(Disposition.is_default_on_reveal.is_(True))
            )
            if not reveal_check.scalars().first():
                em_contato_res = await session.execute(
                    select(Disposition).where(
                        Disposition.name.ilike("%Em Contato%"),
                        Disposition.is_active.is_(True)
                    )
                )
                em_contato_disp = em_contato_res.scalars().first()
                if em_contato_disp:
                    em_contato_disp.is_default_on_reveal = True
                    await session.commit()
            sem_tab_check = await session.execute(
                select(Disposition).where(
                    or_(
                        Disposition.name.ilike("%Sem Tabulação%"),
                        Disposition.category.ilike("%Sem Tabulação%")
                    )
                )
            )
            if not sem_tab_check.scalars().first():
                sem_tab_disp = Disposition(
                    name="Primeiro Contato",
                    category="Sem Tabulação",
                    has_timeout=True,
                    timeout_minutes=15
                )
                session.add(sem_tab_disp)
                await session.commit()

        # Seed de Canais Padrão
        chan_res = await session.execute(select(Channel))
        existing_channels = chan_res.scalars().all()
        if not existing_channels:
            logger.info("Nenhum canal encontrado. Criando canais padrão...")
            all_units_res = await session.execute(select(Unit))
            all_units = list(all_units_res.scalars().all())
            default_channels = [
                Channel(name="Meta", code="META_ADS", units=all_units),
                Channel(name="Google", code="GOOGLE_ADS", units=all_units),
                Channel(name="WhatsApp", code="WHATSAPP_DIRECT", units=all_units),
                Channel(name="Site", code="WEBSITE", units=all_units),
            ]
            session.add_all(default_channels)
            await session.commit()
            logger.info("Canais padrão criados com sucesso!")

        # Seed de Categorias Padrão
        cat_res = await session.execute(select(Category))
        existing_categories = cat_res.scalars().all()
        if not existing_categories:
            logger.info("Nenhuma categoria encontrada. Criando categorias padrão...")
            default_categories = [
                Category(name="Negociação", description="Leads em fase de contato, proposta ou tratativa comercial", color="amber"),
                Category(name="Venda", description="Leads que fecharam negócio ou converteram em venda", color="emerald"),
                Category(name="Perda", description="Leads desqualificados, sem interesse ou desistentes", color="rose"),
                Category(name="Atendimento", description="Atendimentos gerais e suporte inicial", color="blue"),
            ]
            session.add_all(default_categories)
            await session.commit()
            logger.info("Categorias padrão criadas com sucesso!")

        # Seed de Calendário e Feriados Padrão
        cal_res = await session.execute(select(CalendarConfig))
        existing_cal = cal_res.scalars().first()
        if not existing_cal:
            logger.info("Configuração de calendário não encontrada. Criando configuração padrão...")
            default_cal = CalendarConfig(
                pause_on_weekends=True,
                pause_on_holidays=True,
                pause_night_shift=True,
                work_start_hour=7,
                work_end_hour=19,
                work_days=[0, 1, 2, 3, 4],
                timezone="America/Sao_Paulo"
            )
            session.add(default_cal)
            await session.commit()

        holiday_count_res = await session.execute(select(Holiday))
        if not holiday_count_res.scalars().first():
            from app.features.calendar.service import DEFAULT_BRAZILIAN_HOLIDAYS
            logger.info("Cadastrando feriados nacionais padrão no calendário...")
            for h in DEFAULT_BRAZILIAN_HOLIDAYS:
                session.add(Holiday(
                    date=h["date"],
                    name=h["name"],
                    holiday_type=h["holiday_type"],
                    is_recurring=h["is_recurring"],
                    is_active=True
                ))
            await session.commit()
            logger.info("Feriados nacionais padrão cadastrados com sucesso!")

        # Seed da Tabela de Bancos Brasileiros
        bank_count_res = await session.execute(select(Bank))
        if not bank_count_res.scalars().first():
            logger.info("Cadastrando instituições bancárias brasileiras padrão...")
            for b in INITIAL_BANKS:
                session.add(Bank(
                    code=b["code"],
                    name=b["name"],
                    is_active=True
                ))
            await session.commit()
            logger.info(f"{len(INITIAL_BANKS)} bancos cadastrados com sucesso!")

        # Seed da Tabela de Agências Mercantil
        agency_count_res = await session.execute(select(MercantilAgency))
        if not agency_count_res.scalars().first():
            agencies_file = Path(__file__).resolve().parent / "agencias_mercantil.json"
            if agencies_file.exists():
                with open(agencies_file, "r", encoding="utf-8") as f:
                    agencies_data = json.load(f)
                logger.info("Cadastrando agências do Banco Mercantil...")
                seen_nums = set()
                for ag in agencies_data:
                    num = str(ag.get("numeroAgencia", "")).strip()
                    if not num or num in seen_nums:
                        continue
                    seen_nums.add(num)
                    session.add(MercantilAgency(
                        numero_agencia=num,
                        nome_agencia=str(ag.get("nomeAgencia", "")).strip(),
                        endereco=str(ag.get("endereco", "")).strip() or None,
                        bairro=str(ag.get("bairro", "")).strip() or None,
                        cidade=str(ag.get("cidade", "")).strip() or None,
                        uf=str(ag.get("uf", "")).strip().upper() or None,
                        is_active=True
                    ))
                await session.commit()
                logger.info(f"{len(seen_nums)} agências Mercantil cadastradas com sucesso!")
