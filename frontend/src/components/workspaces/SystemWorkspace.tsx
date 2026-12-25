import { RefreshCw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import type { LoopbackApiClient } from "../../api/client";
import {
  CURRENT_GOVERNANCE_SNAPSHOT,
  type DoctorData,
  type InspectionProfile,
} from "../../api/contracts";
import { Panel, StatusBadge } from "../ui/primitives";

export function SystemWorkspace({ apiClient }: { apiClient: LoopbackApiClient }) {
  const [doctor, setDoctor] = useState<DoctorData | null>(null);
  const [doctorError, setDoctorError] = useState<string | null>(null);
  const [profiles, setProfiles] = useState<InspectionProfile[]>([]);
  const [profilesError, setProfilesError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const loadData = useCallback(async () => {
    setLoading(true);
    setDoctorError(null);
    setProfilesError(null);

    const [docRes, profRes] = await Promise.allSettled([
      apiClient.getDoctor(),
      apiClient.getProfiles(),
    ]);

    if (docRes.status === "fulfilled") {
      setDoctor(docRes.value.data);
    } else {
      setDoctorError(
        docRes.reason instanceof Error
          ? docRes.reason.message
          : "Falha ao executar diagnóstico do backend."
      );
    }

    if (profRes.status === "fulfilled") {
      const list = profRes.value.data?.profiles;
      setProfiles(Array.isArray(list) ? list : []);
    } else {
      setProfilesError(
        profRes.reason instanceof Error
          ? profRes.reason.message
          : "Falha ao consultar perfis de inspeção."
      );
    }
    setLoading(false);
  }, [apiClient]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const tools = doctor?.tools ? Object.entries(doctor.tools) : [];
  const features = doctor?.feature_availability ? Object.entries(doctor.feature_availability) : [];

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[var(--text-primary)]">
            Sistema
          </h1>
          <p className="mt-0.5 text-sm text-[var(--text-secondary)]">
            Diagnóstico local (doctor), perfis declarativos e invariantes de governança.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void loadData()}
          className="inline-flex items-center gap-1.5 rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-panel)] px-2.5 py-1.5 text-xs text-[var(--text-primary)] hover:bg-[var(--surface-hover)]"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Atualizar diagnóstico
        </button>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        <Panel
          title="Escopo de Garantia"
          subtitle={`assurance_scope = "${CURRENT_GOVERNANCE_SNAPSHOT.assurance_scope}"`}
          actions={<StatusBadge tone="uncalibrated" label="structural_only" />}
        >
          <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
            <code>parameters_calibrated = false</code> e <code>min_savings_pct = null</code>.
            Nenhuma promoção automática de limiares ou calibração oficial está ativa.
          </p>
        </Panel>

        <Panel
          title="Perfil hdr_strict"
          subtitle="HEIC 10-bit PQ/HLG / Display P3"
          actions={<StatusBadge tone="non_operational" label="non_operational" />}
        >
          <p className="text-xs leading-relaxed text-[var(--text-secondary)]">
            Permanece bloqueado fail-closed até validação empírica com corpus real (
            <code>TD-002</code> / <code>DEC-011</code> abertos).
          </p>
        </Panel>
      </div>

      <Panel
        title="Diagnóstico do Ambiente"
        subtitle="GET /api/v1/system/doctor"
        actions={
          <StatusBadge
            tone={doctorError ? "non_operational" : loading ? "info" : "operational"}
            label={doctorError ? "erro operacional" : loading ? "carregando" : "ativo"}
          />
        }
      >
        {doctorError ? (
          <p className="text-xs text-[var(--text-secondary)]" data-testid="system-doctor-error">
            {doctorError}
          </p>
        ) : !doctor ? (
          <p className="text-xs text-[var(--text-muted)]">Executando diagnóstico…</p>
        ) : (
          <div className="flex flex-col gap-3 text-xs">
            {tools.length > 0 && (
              <div>
                <h3 className="mb-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  Ferramentas Externas
                </h3>
                <div className="grid gap-1.5 sm:grid-cols-2">
                  {tools.map(([name, info]) => {
                    const available = Boolean(info?.available);
                    return (
                      <div
                        key={name}
                        className="flex items-center justify-between rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] px-2.5 py-1.5"
                      >
                        <span className="font-mono text-[var(--text-primary)]">{name}</span>
                        <StatusBadge
                          tone={available ? "operational" : "uncalibrated"}
                          label={available ? "disponível" : "indisponível"}
                        />
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {features.length > 0 && (
              <div>
                <h3 className="mb-1.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                  Capacidades
                </h3>
                <div className="grid gap-1.5 sm:grid-cols-2">
                  {features.map(([name, info]) => {
                    const available = Boolean(info?.available);
                    return (
                      <div
                        key={name}
                        className="flex items-center justify-between rounded-[var(--radius-sm)] border border-[var(--border-subtle)] bg-[var(--surface-canvas)] px-2.5 py-1.5"
                      >
                        <span className="font-mono text-[var(--text-primary)]">{name}</span>
                        <StatusBadge
                          tone={available ? "operational" : "uncalibrated"}
                          label={available ? "disponível" : "indisponível"}
                        />
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
        )}
      </Panel>

      <Panel
        title="Perfis de Inspeção"
        subtitle="GET /api/v1/inspection/profiles"
        actions={
          <StatusBadge
            tone={profilesError ? "non_operational" : "info"}
            label={profilesError ? "erro" : `${profiles.length} perfil(is)`}
          />
        }
      >
        {profilesError ? (
          <p className="text-xs text-[var(--text-secondary)]">{profilesError}</p>
        ) : loading && profiles.length === 0 ? (
          <p className="text-xs text-[var(--text-muted)]">Carregando perfis…</p>
        ) : profiles.length === 0 ? (
          <p className="text-xs text-[var(--text-muted)]">Nenhum perfil retornado pelo backend.</p>
        ) : (
          <ul className="divide-y divide-[var(--border-subtle)]" data-testid="system-profiles-list">
            {profiles.map((profile) => {
              const isCalibrated = profile.parameters_calibrated === true;
              const isHdr = profile.profile_id === "hdr_strict";
              return (
                <li
                  key={profile.profile_id}
                  className="flex flex-wrap items-center justify-between gap-2 py-2 text-xs"
                >
                  <div>
                    <span className="font-mono font-medium text-[var(--text-primary)]">
                      {profile.profile_id}
                    </span>
                    {profile.version && (
                      <span className="ml-1.5 font-mono text-[10px] text-[var(--text-muted)]">
                        v{profile.version}
                      </span>
                    )}
                    {profile.description && (
                      <p className="mt-0.5 text-[11px] text-[var(--text-secondary)]">
                        {profile.description}
                      </p>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {isHdr ? (
                      <StatusBadge tone="non_operational" label="non_operational" />
                    ) : (
                      <StatusBadge
                        tone={isCalibrated ? "operational" : "uncalibrated"}
                        label={isCalibrated ? "calibrado" : "não calibrado"}
                      />
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </Panel>
    </div>
  );
}
