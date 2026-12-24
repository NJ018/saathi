import { useId } from "react";
import { MoodFace } from "./Ui";

export default function MoodPicker({ options, value, onChange, legend, className, describedBy, disabled = false }) {
  const name = useId();
  return <fieldset className={className} aria-describedby={describedBy} disabled={disabled}>
    <legend>{legend}</legend>
    <div className="mood-options">
      {options.map(mood => <label className="mood-option" key={mood.id} data-mood={mood.id}>
        <input className="sr-only" type="radio" name={name} value={mood.id} checked={value === mood.id} onChange={() => onChange(mood.id)}/>
        <MoodFace mood={mood}/><span>{mood.label}</span>
      </label>)}
    </div>
  </fieldset>;
}
