// The store: browsing, installing and uninstalling.
import { useState } from "react";
import { isOnline, profilesOf, send, type Live } from "../api";
import { Card, ProfileSelect, useCommand, useProfile, useQuery } from "../ui";

const PAGE = 10;

interface Module {
  moduleId: number;
  moduleName: string;
  label: string;
  description: string;
  installed: boolean;
}

interface Detail extends Module {
  source: string;
  maintainer: string;
  repoUrl: string;
  tags: string[];
  usedBy: number[];
  fields: { key: string; label: string; required: boolean; fieldType: string }[];
}

interface Progress {
  status?: string;
  phase?: string;
  percent?: number;
  error?: string;
}

const PHASES: Record<string, string> = { clone: "stahuje se", npm: "instalují se balíčky" };

function ModuleDetail({ moduleId, topics, reload }: { moduleId: number; topics: Live["topics"]; reload: unknown }) {
  const profiles = profilesOf(topics);
  const [profileId, setProfileId] = useProfile(profiles);
  const { run, error } = useCommand();
  const [refused, setRefused] = useState("");
  const [description, setDescription] = useState<string | null>(null);
  const module = useQuery("data", "catalog-get", { moduleId }, reload) as Detail | null;
  if (!module) return null;
  const online = isOnline(topics, "modules");
  const progress = topics[`smartmirror/modules/state/install/${module.moduleName}`] as Progress | undefined;
  const nameOf = (id: number) => profiles.find((p) => p.profileId === id)?.name ?? `#${id}`;

  const uninstall = async () => {
    const result = await send("modules", "uninstall", { moduleId, profileId });
    const users = result.ok ? undefined : result.profileIds as number[] | undefined;
    setRefused(result.ok ? "" : users ? `Nejde odinstalovat, používá ho: ${users.map(nameOf).join(", ")}`
      : `uninstall: ${result.error}`);
  };
  const describe = async () => {
    const result = await send("modules", "description", { moduleId });
    setDescription(result.ok ? String(result.data.markdown) || "Bez README." : `description: ${result.error}`);
  };
  return (
    <div className="detail">
      <p>{module.description || "Bez popisu."}</p>
      <p className="note">
        {[module.source, module.maintainer, module.repoUrl, ...module.tags].filter(Boolean).join(" · ")}
      </p>
      <p className="note">
        Nastavení: {module.fields.map((f) => `${f.label}${f.required ? " *" : ""}`).join(", ") || "žádné"}
      </p>
      <p className="note">Používají profily: {module.usedBy.map(nameOf).join(", ") || "nikdo"}</p>
      <div className="row wrap">
        {module.installed ? module.source !== "custom" && (
          <>
            <ProfileSelect profiles={profiles} value={profileId} onChange={setProfileId} />
            <button type="button" disabled={!online} onClick={uninstall}>Odinstalovat</button>
          </>
        ) : (
          <button type="button" disabled={!online || progress?.status === "running"}
            onClick={() => run("modules", "install", { moduleId })}>Nainstalovat</button>
        )}
        <button type="button" disabled={!online} onClick={describe}>Podrobný popis</button>
        {progress?.status === "running" && (
          <>
            <progress max={100} value={progress.percent} aria-label="Průběh instalace" />
            <span className="note">{PHASES[progress.phase ?? ""]}</span>
          </>
        )}
      </div>
      {progress?.status === "error" && !module.installed && (
        <p className="error" role="alert">Instalace se nepovedla: {progress.error}</p>
      )}
      {refused && <p className="error" role="alert">{refused}</p>}
      {error}
      {description !== null && <pre className="readme">{description}</pre>}
    </div>
  );
}

export function Catalog({ topics, changes }: Pick<Live, "topics" | "changes">) {
  const [search, setSearch] = useState("");
  const [installed, setInstalled] = useState(false);
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState<number | null>(null);
  const page = useQuery("data", "catalog-list",
    isOnline(topics, "data") ? { offset, limit: PAGE, search, tag: "", installed } : null, changes.catalog);
  const modules = (page?.modules ?? []) as Module[];
  const total = Number(page?.total ?? 0);

  return (
    <Card title="Katalog modulů" note={`nalezeno ${total}`}>
      <div className="row">
        <input className="grow" value={search} placeholder="Hledat" aria-label="Hledat v katalogu"
          onChange={(e) => { setSearch(e.target.value); setOffset(0); }} />
        <label className="row">
          <input type="checkbox" checked={installed}
            onChange={(e) => { setInstalled(e.target.checked); setOffset(0); }} />
          jen nainstalované
        </label>
      </div>
      {total === 0 && !search && !installed && (
        <p className="note">Obchod je prázdný. Naplní ho: dev/v1.sh run python -m features.data.store_import</p>
      )}
      <div className="catalog">
        {modules.map((m) => (
          <div key={m.moduleId}>
            <button type="button" className="module" aria-expanded={open === m.moduleId}
              onClick={() => setOpen(open === m.moduleId ? null : m.moduleId)}>
              <strong>{m.label}</strong> <span className="note">{m.moduleName}{m.installed && ", nainstalovaný"}</span>
            </button>
            {open === m.moduleId && <ModuleDetail moduleId={m.moduleId} topics={topics} reload={`${changes.catalog} ${changes.scenes}`} />}
          </div>
        ))}
      </div>
      <div className="row">
        <button type="button" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>Předchozí</button>
        <button type="button" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>Další</button>
        <span className="note">{total > 0 && `${offset + 1} až ${Math.min(offset + PAGE, total)}`}</span>
      </div>
    </Card>
  );
}
