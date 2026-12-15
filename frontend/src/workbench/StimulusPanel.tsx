import {ChevronDown, Crosshair} from 'lucide-react';
import type {Backend, Config, Dynamics, NeuralModel, Sample, State, StimulusChange} from '../types';
import {backendNames, configForCircuit, dynamicsNames, modelNames, modelSwitch} from '../models';
import {fmt} from '../format';
import {throttled} from '../draft';
import {useEffect, useRef, useState} from 'react';
import {useCircuitList} from '../connectome/useCircuit';
import {bodiless, sideBalanced} from '../connectome/build';

type FlyVisStatus = {
  available: boolean;
  reason: string;
  circuit: string;
  circuit_has_bridge: boolean;
};

// Whether FlyVis eyes can drive the current circuit; checked when the circuit changes.
function useFlyVis(circuit: string | undefined): FlyVisStatus | null {
  const [status, setStatus] = useState<FlyVisStatus | null>(null);
  useEffect(() => {
    let cancelled = false;
    fetch('/api/vision/flyvis')
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!cancelled) setStatus(data);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [circuit]);
  return status;
}
import {Arena} from './Arena';

type TorchStatus = {available: boolean; reason: string};

// Whether this server can run the torch (GPU) brain backend; from /api/capabilities, checked once.
function useTorchBackend(): TorchStatus | null {
  const [status, setStatus] = useState<TorchStatus | null>(null);
  useEffect(() => {
    let cancelled = false;
    fetch('/api/capabilities')
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (!cancelled && data?.torch_backend) setStatus(data.torch_backend);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, []);
  return status;
}

// Circuit and dynamics of the connectome model. Either change starts a fresh run.
function CircuitSelect({
  state,
  disabled,
  reset,
}: {
  state: State;
  disabled: boolean;
  reset: (override?: Partial<Config>) => void;
}) {
  const {circuits} = useCircuitList();
  const current = state.config.connectome_parameters;
  const usable = circuits.filter((c) => !c.error);
  const listed = usable.some((c) => c.name === current.circuit)
    ? usable
    : [{name: current.circuit}, ...usable];
  const torch = useTorchBackend();
  const choose = (circuit: string, dynamics: Dynamics) => {
    const next = configForCircuit(state.config, circuit, dynamics);
    reset({neural_model: 'connectome', connectome_parameters: next.connectome_parameters});
  };
  const chooseBackend = (backend: Backend) =>
    reset({
      neural_model: 'connectome',
      connectome_parameters: {...state.config.connectome_parameters, backend},
    });
  const backend = current.backend ?? 'cpu';
  return (
    <>
      <label className="field-label sensory-select">
        Circuit
        <div className="select-wrap">
          <select
            aria-label="Connectome circuit"
            disabled={disabled}
            value={current.circuit}
            onChange={(e) => choose(e.target.value, current.dynamics)}
          >
            {listed.map((c) => (
              <option key={c.name} value={c.name} disabled={bodiless(c)}>
                {c.name}
                {bodiless(c) ? ` · ${c.species ?? 'another animal'}, no body: open loop only` : ''}
                {c.neurons ? ` · ${c.neurons.toLocaleString()} neurons` : ''}
                {'edited' in c && c.edited
                  ? ` · edited copy of ${c.edited.parent}, not measured`
                  : ''}
                {c.committed === false ? ' · local' : ''}
                {sideBalanced(c) ? ' · left/right balanced' : ''}
              </option>
            ))}
          </select>
          <ChevronDown size={14} />
        </div>
      </label>
      <label className="field-label sensory-select">
        Dynamics
        <div className="select-wrap">
          <select
            aria-label="Connectome dynamics"
            disabled={disabled}
            value={current.dynamics}
            onChange={(e) => choose(current.circuit, e.target.value as Dynamics)}
          >
            {(Object.keys(dynamicsNames) as Dynamics[]).map((d) => (
              <option key={d} value={d}>
                {dynamicsNames[d]}
              </option>
            ))}
          </select>
          <ChevronDown size={14} />
        </div>
      </label>
      <label
        className="field-label sensory-select"
        title={
          torch && !torch.available
            ? torch.reason
            : 'GPU: rate dynamics match the CPU within float rounding; spiking dynamics agree in distribution'
        }
      >
        Brain backend
        <div className="select-wrap">
          <select
            aria-label="Brain backend"
            disabled={disabled}
            value={backend}
            onChange={(e) => chooseBackend(e.target.value as Backend)}
          >
            {(Object.keys(backendNames) as Backend[]).map((b) => (
              <option
                key={b}
                value={b}
                disabled={b === 'torch' && b !== backend && !torch?.available}
              >
                {backendNames[b]}
                {b === 'torch' && torch && !torch.available ? ' · unavailable' : ''}
              </option>
            ))}
          </select>
          <ChevronDown size={14} />
        </div>
      </label>
    </>
  );
}

// The intensity slider keeps its own value while it is dragged or stepped with the keys: values go
// to the server at most every 200 ms and once more on release, and the server's value shows again
// once the last one is answered. It is never disabled by its own request, so a drag continues and
// keyboard focus stays.
function IntensitySlider({
  value,
  disabled,
  commit,
}: {
  value: number | undefined;
  disabled: boolean;
  commit: (intensity: number) => Promise<unknown>;
}) {
  const [held, setHeld] = useState<number | null>(null);
  const latest = useRef(commit);
  latest.current = commit;
  const answer = useRef<Promise<unknown> | null>(null);
  const [sender] = useState(() =>
    throttled((v: number) => {
      answer.current = latest.current(v);
    }, 200),
  );
  const release = () => {
    sender.flush();
    const waiting = answer.current;
    if (!waiting) return setHeld(null);
    void waiting.finally(() => {
      if (answer.current !== waiting) return;
      answer.current = null;
      setHeld(null);
    });
  };
  const shown = held ?? value;
  return (
    <label className="slider-label">
      <span>Intensity</span>
      <b>
        {fmt(shown, 1)}
        <small>a.u.</small>
      </b>
      <input
        aria-label="Stimulus intensity"
        type="range"
        min="0"
        max="2"
        step=".1"
        value={shown ?? 1}
        disabled={disabled}
        onChange={(e) => {
          const v = Number(e.target.value);
          setHeld(v);
          sender.push(v);
        }}
        onPointerUp={release}
        onKeyUp={release}
        onBlur={release}
      />
    </label>
  );
}

export type Draft = {x: string; y: string};

export function StimulusPanel({
  state,
  editDisabled,
  running,
  reset,
  moveTarget,
  draft,
  setDraft,
}: {
  state: State | null;
  editDisabled: boolean;
  running: boolean;
  reset: (override?: Partial<Config>) => Promise<unknown>;
  moveTarget: (change: StimulusChange) => Promise<unknown>;
  draft: Draft;
  setDraft: (draft: Draft | ((previous: Draft) => Draft)) => void;
}) {
  const sample: Sample | undefined = state?.sample ?? undefined;
  const stimulus = state?.config.stimulus;
  const flyvis = useFlyVis(state?.config.connectome_parameters.circuit);
  // With FlyVis eyes the circuit reads FlyVis cell types, not one value per side; these are summaries.
  const flyvisActive = state?.config.sensor_model === 'flyvis';
  // Why a model switch also changed the sensor; cleared by the next selection here.
  const [note, setNote] = useState<string | null>(null);
  const chooseModel = async (model: NeuralModel) => {
    if (!state) return;
    const change = modelSwitch(state.config, model);
    setNote(null);
    if (await reset(change.override)) setNote(change.note);
  };
  const flyvisProblem =
    state?.config.engine !== 'flygym'
      ? 'needs the FlyGym body'
      : state?.config.neural_model !== 'connectome'
        ? 'needs the connectome model'
        : !flyvis
          ? 'checking…'
          : !flyvis.available
            ? 'not installed'
            : !flyvis.circuit_has_bridge
              ? 'this circuit has no FlyVis bridge'
              : '';
  return (
    <section className="stimulus-panel panel">
      <div className="panel-heading">
        <div>
          <Crosshair size={16} />
          <h2>Stimulus</h2>
        </div>
        <span className="mini-badge">
          {
            {vision: 'COMPOUND EYE', flyvis: 'FLYVIS', geometric: 'GEOMETRIC'}[
              state?.config.sensor_model ?? 'geometric'
            ]
          }
        </span>
      </div>
      <div className="inspector-body">
        <label className="field-label sensory-select">
          Sensor model
          <div className="select-wrap">
            <select
              aria-label="Sensor model"
              disabled={editDisabled || running}
              value={state?.config.sensor_model ?? 'geometric'}
              onChange={(e) => {
                setNote(null);
                void reset({sensor_model: e.target.value as Config['sensor_model']});
              }}
            >
              <option value="geometric">Geometric bearing</option>
              <option value="vision" disabled={state?.config.engine !== 'flygym'}>
                Rendered compound eyes
              </option>
              <option value="flyvis" disabled={!!flyvisProblem}>
                FlyVis eyes (optic-lobe network){flyvisProblem ? ` · ${flyvisProblem}` : ''}
              </option>
            </select>
            <ChevronDown size={14} />
          </div>
        </label>
        <label className="field-label sensory-select">
          Neural model
          <div className="select-wrap">
            <select
              aria-label="Neural model"
              disabled={editDisabled || running}
              value={state?.config.neural_model ?? 'engineered'}
              onChange={(e) => void chooseModel(e.target.value as NeuralModel)}
            >
              {(Object.keys(modelNames) as NeuralModel[]).map((model) => (
                <option key={model} value={model}>
                  {modelNames[model]}
                </option>
              ))}
            </select>
            <ChevronDown size={14} />
          </div>
        </label>
        {note && (
          <p className="microcopy" role="status">
            {note}
          </p>
        )}
        {state?.config.neural_model === 'connectome' && (
          <CircuitSelect state={state} disabled={editDisabled || running} reset={reset} />
        )}
        <div className="target-map">
          <Arena state={state} compact disabled={editDisabled} onTarget={moveTarget} />
          <span className="map-hint">Click or use arrow keys</span>
          <span className="map-legend">
            <i />
            Target
          </span>
        </div>
        <div className="coordinate-fields">
          {(['x', 'y'] as const).map((axis) => (
            <label key={axis}>
              <span>{axis.toUpperCase()}</span>
              <input
                aria-label={`Target ${axis.toUpperCase()} position`}
                type="number"
                min="-40"
                max="40"
                step="1"
                value={draft[axis]}
                disabled={editDisabled}
                onChange={(e) => setDraft({...draft, [axis]: e.target.value})}
                onBlur={() => {
                  const v = Number(draft[axis]);
                  if (
                    draft[axis] !== '' &&
                    Number.isFinite(v) &&
                    v >= -40 &&
                    v <= 40 &&
                    v !== stimulus?.[axis]
                  )
                    moveTarget({[axis]: v});
                  else if (stimulus)
                    setDraft((prev) => ({...prev, [axis]: String(stimulus[axis])}));
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') e.currentTarget.blur();
                }}
              />
              <small>mm</small>
            </label>
          ))}
        </div>
        <IntensitySlider
          value={stimulus?.intensity}
          disabled={editDisabled}
          commit={(intensity) => moveTarget({intensity})}
        />
        <div className="sensor-readouts">
          <div>
            <span>
              <i className="legend-dot left" />
              {flyvisActive ? 'Left eye · FlyVis mean' : 'Left sensor'}
            </span>
            <b>{fmt(sample?.sensors.left, 3)}</b>
          </div>
          <div>
            <span>
              <i className="legend-dot right" />
              {flyvisActive ? 'Right eye · FlyVis mean' : 'Right sensor'}
            </span>
            <b>{fmt(sample?.sensors.right, 3)}</b>
          </div>
        </div>
        <p className="microcopy">
          {state?.config.sensor_model === 'vision'
            ? 'Green contrast from rendered eye images.'
            : state?.config.sensor_model === 'flyvis'
              ? 'Rendered eye images run through FlyVis; its cell types drive the circuit’s visual neurons by FlyWire synapse counts.'
              : 'Bearing + distance approximation. Select compound eyes for rendered visual input.'}{' '}
          Changing the sensor, neural model, circuit or dynamics starts a fresh run.
        </p>
      </div>
    </section>
  );
}
