// Browsing the store. Installing comes in step 18.
import { useState } from "react";
import { isOnline, type Live } from "../api";
import { Card, useQuery } from "../ui";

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

function ModuleDetail({ moduleId, reload }: { moduleId: number; reload: unknown }) {
  const module = useQuery("data", "catalog-get", { moduleId }, reload) as Detail | null;
  if (!module) return null;
  return (
    <div className="detail">
      <p>{module.description || "Bez popisu."}</p>
      <p className="note">
        {[module.source, module.maintainer, module.repoUrl, ...module.tags].filter(Boolean).join(" · ")}
      </p>
      <p className="note">
        Nastavení: {module.fields.map((f) => `${f.label}${f.required ? " *" : ""}`).join(", ") || "žádné"}
      </p>
      <p className="note">Používají profily: {module.usedBy.join(", ") || "nikdo"}</p>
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
            {open === m.moduleId && <ModuleDetail moduleId={m.moduleId} reload={changes.catalog} />}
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
