import { fr } from "../i18n/fr.js";
import { addHours, dateOnly, fromDateInput, timeOnly } from "../utils/time.js";
import { FilterSelect, FilterText } from "./FilterBar.jsx";

const HOURS = Array.from({ length: 24 }, (_, hour) => `${String(hour).padStart(2, "0")}:00`);

export default function ForecastStartFields({ startAt, meta, onChange }) {
  const selected = startAt || (meta?.as_of ? addHours(meta.as_of, 1) : "");
  const date = dateOnly(selected);
  const hour = timeOnly(selected) || "00:00";
  return (
    <>
      <FilterText type="date" label={fr.ui.forecastStartDate} value={date} min={meta?.first_forecast_date}
                  onChange={(e) => onChange(e.currentTarget.value ? fromDateInput(e.currentTarget.value, hour) : "")} />
      <FilterSelect label={fr.ui.forecastStartHour} data={HOURS} value={hour} disabled={!date}
                    clearable={false} allowDeselect={false}
                    onChange={(value) => value && onChange(fromDateInput(date, value))} />
    </>
  );
}
