// Placing modules on a picture of the mirror, the same way as in the app: tap
// a module and then a place. Scenes, their times and settings of modules too.
import { useEffect, useState, type FormEvent } from "react";
import { isOnline, profilesOf, send, type Live } from "../api";
import {
  Fields, useInstalled, usePreview, useScenes, type Field, type Place, type ProfileModule, type Scene,
} from "../scenes";
import { Card, ProfileSelect, Toggle, useCommand, useProfile } from "../ui";

// In the order of the mirror, from the top.
const REGIONS: { id: string; label: string; wide?: boolean }[] = [
  { id: "top_bar", label: "Horní lišta", wide: true },
  { id: "top_left", label: "Vlevo nahoře" },
  { id: "top_center", label: "Nahoře uprostřed" },
  { id: "top_right", label: "Vpravo nahoře" },
  { id: "upper_third", label: "Horní třetina", wide: true },
  { id: "middle_center", label: "Střed", wide: true },
  { id: "lower_third", label: "Dolní třetina", wide: true },
  { id: "bottom_left", label: "Vlevo dole" },
  { id: "bottom_center", label: "Dole uprostřed" },
  { id: "bottom_right", label: "Vpravo dole" },
  { id: "bottom_bar", label: "Dolní lišta", wide: true },
];

/** What is held and waits for a place. */
type Held =
  | { kind: "own"; profileModuleId: number }
  | { kind: "new"; moduleId: number }
  | { kind: "placed"; index: number }
  | null;

/** "30 6 * * *" -> "06:30". Null for anything else than once a day. */
const timeOf = (cron: string | null) => {
  const match = /^(\d{1,2}) (\d{1,2}) \* \* \*$/.exec(cron ?? "");
  return match && `${match[2].padStart(2, "0")}:${match[1].padStart(2, "0")}`;
};
const cronOf = (time: string) => {
  const [hour, minute] = time.split(":").map(Number);
  return `${minute} ${hour} * * *`;
};
const timesOf = (scene: Scene) =>
  scene.fromCron === null ? "jindy" : `${timeOf(scene.fromCron) ?? scene.fromCron}–${timeOf(scene.toCron) ?? scene.toCron}`;

function SceneTime({ scene, onChange }: { scene: Scene; onChange: (scene: Scene) => void }) {
  if (scene.fromCron === null) return <span className="note">zobrazí se, když neplatí žádná jiná scéna</span>;
  const from = timeOf(scene.fromCron);
  const to = timeOf(scene.toCron);
  // Not every day at the same time, two hours are not enough for that.
  if (!from || !to) {
    return (
      <>
        <input className="cron" value={scene.fromCron} aria-label="Začátek (cron)"
          onChange={(e) => onChange({ ...scene, fromCron: e.target.value })} />
        <input className="cron" value={scene.toCron ?? ""} aria-label="Konec (cron)"
          onChange={(e) => onChange({ ...scene, toCron: e.target.value })} />
      </>
    );
  }
  return (
    <>
      <label className="row">od
        <input type="time" value={from}
          onChange={(e) => e.target.value && onChange({ ...scene, fromCron: cronOf(e.target.value) })} />
      </label>
      <label className="row">do
        <input type="time" value={to}
          onChange={(e) => e.target.value && onChange({ ...scene, toCron: cronOf(e.target.value) })} />
      </label>
      {from === to && <span className="error">začátek a konec se musí lišit</span>}
      {from > to && <span className="note">přes půlnoc</span>}
    </>
  );
}

export function Placement({ topics, changes }: Pick<Live, "topics" | "changes">) {
  const profiles = profilesOf(topics);
  const [profileId, setProfileId] = useProfile(profiles);
  const { run, error } = useCommand();
  const { scenes, setScenes, save, modules, isChanged, discard } = useScenes(profileId, changes, run);
  const installed = useInstalled(`${changes.catalog} ${isOnline(topics, "data")}`);
  const [open, setOpen] = useState(0);
  const [held, setHeld] = useState<Held>(null);
  // The form with settings: of a new module that has its place, or of an own one.
  const [setup, setSetup] = useState<
    { moduleId: number; fields: Field[]; position?: string; profileModuleId?: number } | null>(null);
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [problem, setProblem] = useState("");
  const scene = scenes[open] as Scene | undefined;
  const [preview, setPreview] = usePreview(scene, scene ? timesOf(scene) : "", run);

  const putDown = () => { setHeld(null); setSetup(null); setValues({}); setProblem(""); };
  const show = (index: number) => { setOpen(index); putDown(); };
  useEffect(() => show(0), [profileId]);

  const labelOf = (moduleId: number, fallback: string) =>
    installed.find((m) => m.moduleId === moduleId)?.label ?? fallback;
  const nameOf = (id: number) => {
    const module = modules.find((m) => m.profileModuleId === id);
    if (!module) return `#${id}`;
    const isTwice = modules.some((m) => m.moduleId === module.moduleId && m.profileModuleId !== id);
    return labelOf(module.moduleId, module.moduleName) + (isTwice ? ` #${id}` : "");
  };

  const change = (changed: Scene) => setScenes(scenes.map((s, i) => (i === open ? changed : s)));
  const setPlaces = (places: Place[]) => { if (scene) change({ ...scene, modules: places }); };

  const addAndPlace = async (moduleId: number, position: string) => {
    if (!scene) return;
    const result = await send("data", "profile-module-add", { profileId, moduleId, placement: "region", values });
    if (!result.ok) {
      setProblem(`Modul se nepodařilo přidat: ${result.error}`);
      return;
    }
    setPlaces([...scene.modules, { profileModuleId: Number(result.data.profileModuleId), position }]);
    putDown();
  };

  /** The module of the profile that is held, wherever it was taken from. */
  const heldId = held?.kind === "own" ? held.profileModuleId
    : held?.kind === "placed" ? scene?.modules[held.index]?.profileModuleId : undefined;
  const heldModule = modules.find((m) => m.profileModuleId === heldId);

  const fieldsOf = async (moduleId: number) => {
    const detail = await send("data", "catalog-get", { moduleId });
    if (detail.ok) return detail.data.fields as Field[];
    setProblem(`Modul nejde načíst: ${detail.error}`);
    return null;
  };

  const openSettings = async (module: ProfileModule) => {
    const fields = await fieldsOf(module.moduleId);
    if (!fields) return;
    if (fields.length === 0) {
      setProblem("Tenhle modul nemá co nastavit.");
      return;
    }
    setValues(module.values);
    setSetup({ moduleId: module.moduleId, fields, profileModuleId: module.profileModuleId });
  };

  const saveSettings = async (event: FormEvent) => {
    event.preventDefault();
    if (!setup) return;
    if (setup.position) {
      await addAndPlace(setup.moduleId, setup.position);
      return;
    }
    const placement = modules.find((m) => m.profileModuleId === setup.profileModuleId)?.placement;
    if (await run("data", "profile-module-update", { profileModuleId: setup.profileModuleId, placement, values })) putDown();
  };

  const removeFromProfile = async (id: number) => {
    if (!await run("data", "profile-module-remove", { profileModuleId: id })) return;
    // Unsaved scenes must not keep it, they could not be saved.
    if (isChanged) {
      setScenes(scenes.map((s) => ({ ...s, modules: s.modules.filter((m) => m.profileModuleId !== id) })));
    }
    putDown();
  };

  const placeAt = async (position: string) => {
    if (!scene || !held) return;
    switch (held.kind) {
      case "own":
        setPlaces([...scene.modules, { profileModuleId: held.profileModuleId, position }]);
        putDown();
        break;
      case "placed": {
        // To the end of the new place.
        const moved = { ...scene.modules[held.index], position };
        setPlaces([...scene.modules.filter((_, i) => i !== held.index), moved]);
        putDown();
        break;
      }
      case "new": {
        const fields = await fieldsOf(held.moduleId);
        if (!fields) return;
        if (fields.length > 0) setSetup({ moduleId: held.moduleId, position, fields });
        else await addAndPlace(held.moduleId, position);
      }
    }
  };

  const addScene = (isTimed: boolean) => {
    setScenes([...scenes, {
      sceneId: null, label: isTimed ? "Nová scéna" : "Výchozí", modules: [],
      fromCron: isTimed ? "0 6 * * *" : null, toCron: isTimed ? "0 9 * * *" : null,
    }]);
    show(scenes.length);
  };
  const submit = async () => {
    if (await save() && preview) setPreview(false);
    putDown();
  };

  // One module is in a scene once, as in the app.
  const used = new Set(scene?.modules.map((m) => m.profileModuleId));
  const own = modules.filter((m) => m.placement === "region");
  const notAdded = installed.filter((m) => !modules.some((o) => o.moduleId === m.moduleId));
  const isRestarted = topics["smartmirror/scenes/state"]?.restarted === true;
  const isWrong = scenes.some((s) => s.fromCron !== null && s.fromCron === s.toCron);

  return (
    <Card title="Umístění modulů" online={isOnline(topics, "data") && isOnline(topics, "scenes")}
      note={isChanged ? "neuložené změny" : isRestarted ? "uloženo, zrcadlo se restartovalo" : "uloženo"}>
      <div className="row wrap">
        <ProfileSelect profiles={profiles} value={profileId} onChange={setProfileId} />
        <Toggle on={preview} onChange={setPreview} label="Náhled umístění na zrcadle" />
        <span>náhled na zrcadle</span>
        {preview && isChanged && <span className="note">nově přidaný modul se ukáže až po uložení</span>}
      </div>
      <div className="row wrap">
        {scenes.map((s, i) => (
          <button type="button" key={s.sceneId ?? `new ${i}`} className={i === open ? "chosen" : ""}
            aria-pressed={i === open} onClick={() => show(i)}>
            {s.label || "bez názvu"} <span className="note">{timesOf(s)}</span>
          </button>
        ))}
        <button type="button" onClick={() => addScene(true)}>+ na určitý čas</button>
        {!scenes.some((s) => s.fromCron === null) && (
          <button type="button" onClick={() => addScene(false)}>+ výchozí</button>
        )}
      </div>
      {scene ? (
        <>
          <div className="row wrap">
            <input value={scene.label} aria-label="Název scény" placeholder="Název scény"
              onChange={(e) => change({ ...scene, label: e.target.value })} />
            <SceneTime scene={scene} onChange={change} />
            <button type="button" onClick={() => { setScenes(scenes.filter((_, i) => i !== open)); show(0); }}>
              Smazat
            </button>
          </div>
          <div className={held ? "canvas held" : "canvas"}>
            {REGIONS.map((r) => (
              <div key={r.id} className={r.wide ? "region wide" : "region"} data-region={r.id}>
                <button type="button" className="target" disabled={!held} aria-label={`Umístit: ${r.label}`}
                  onClick={() => placeAt(r.id)}>{r.label}</button>
                {scene.modules.map((m, i) => m.position === r.id && (
                  <button type="button" key={i} aria-pressed={held?.kind === "placed" && held.index === i}
                    className={held?.kind === "placed" && held.index === i ? "chip chosen" : "chip"}
                    onClick={() => { putDown(); setHeld({ kind: "placed", index: i }); }}>
                    {nameOf(m.profileModuleId)}
                  </button>
                ))}
              </div>
            ))}
          </div>
          {setup ? (
            <form className="row wrap" onSubmit={saveSettings}>
              <strong>{labelOf(setup.moduleId, "Modul")}</strong>
              <Fields fields={setup.fields} values={values} onChange={setValues} />
              <button type="submit">{setup.position ? "Umístit" : "Uložit nastavení"}</button>
              <button type="button" onClick={putDown}>Zrušit</button>
            </form>
          ) : (
            <div className="row wrap">
              <span className="note">
                {held ? "Teď ťukni na místo na zrcadle." : "Ťukni na modul, který chceš umístit nebo přesunout."}
              </span>
              {held?.kind === "placed" && (
                <button type="button"
                  onClick={() => { setPlaces(scene.modules.filter((_, i) => i !== held.index)); putDown(); }}>
                  Odebrat ze scény
                </button>
              )}
              {heldModule && (
                <>
                  <button type="button" onClick={() => openSettings(heldModule)}>Nastavit</button>
                  <button type="button" onClick={() => removeFromProfile(heldModule.profileModuleId)}>
                    Odebrat z profilu
                  </button>
                </>
              )}
              {held && <button type="button" onClick={putDown}>Zrušit</button>}
            </div>
          )}
          <div className="row wrap">
            {own.map((m) => {
              const isHeld = held?.kind === "own" && held.profileModuleId === m.profileModuleId;
              return (
                <button type="button" key={m.profileModuleId} disabled={used.has(m.profileModuleId)}
                  aria-pressed={isHeld} className={isHeld ? "chip chosen" : "chip"}
                  onClick={() => { putDown(); setHeld({ kind: "own", profileModuleId: m.profileModuleId }); }}>
                  {nameOf(m.profileModuleId)}
                </button>
              );
            })}
            {notAdded.map((m) => {
              const isHeld = held?.kind === "new" && held.moduleId === m.moduleId;
              return (
                <button type="button" key={`new ${m.moduleId}`} aria-pressed={isHeld}
                  className={isHeld ? "chip chosen" : "chip"}
                  onClick={() => { putDown(); setHeld({ kind: "new", moduleId: m.moduleId }); }}>
                  + {m.label}
                </button>
              );
            })}
          </div>
        </>
      ) : <p className="note">Profil nemá žádnou scénu, zrcadlo mu ukazuje scény výchozího profilu.</p>}
      <div className="row">
        <button type="button" disabled={!isChanged || isWrong} onClick={submit}>Uložit</button>
        {isChanged && <button type="button" onClick={() => { discard(); show(0); }}>Zahodit změny</button>}
      </div>
      {problem && <p className="error" role="alert">{problem}</p>}
      {error}
    </Card>
  );
}
