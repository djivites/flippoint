"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";
import { api, message, type City, type CityRun, type RecordView } from "@/lib/api";
import { useWebGL } from "./three";

const Globe3D = dynamic(() => import("./Globe3D"), { ssr: false });

/** What the console should show: a city being tested, or its result. */
export type Live = { city: City; run: CityRun | null };

const pinned = (city: City, outcome: string) => ({ lon: city.lon, lat: city.lat, outcome });

/** The visitor flips the switch: every press is three new runs on the reporter's setup. */
export default function Cities({ record, live, onLive }: {
  record: RecordView;
  live: Live | null;
  onLive: (live: Live | null) => void;
}) {
  const webgl = useWebGL();
  const [runs, setRuns] = useState<Record<string, CityRun>>({});
  const [running, setRunning] = useState<City | null>(null);
  const [facing, setFacing] = useState(record.cities.find((city) => city.name === "London") ?? record.cities[0]);
  const [problem, setProblem] = useState("");
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);

  async function test(city: City) {
    setProblem("");
    setRunning(city);
    setFacing(city);
    onLive({ city, run: null });
    try {
      const run = await api.city(record.id, city.name);
      if (!here.current) return;
      setRuns((old) => ({ ...old, [city.name]: run }));
      onLive({ city, run });
    } catch (error) {
      if (!here.current) return;
      setProblem(message(error));
      onLive(null);
    } finally {
      if (here.current) setRunning(null);
    }
  }

  const last = live?.run;
  const pins = record.cities.map((city) =>
    pinned(city, running === city ? "testing" : (runs[city.name]?.outcome ?? "untested")),
  );
  return (
    <section className={webgl ? "cities" : "cities plain-cities"} aria-labelledby="cities-title">
      {webgl && (
        <div className="cities-globe">
          <Globe3D meridians={[]} pins={pins} facing={facing.lon * 4} />
        </div>
      )}
      <div>
        <h3 id="cities-title">Now you flip it. Where does the reporter live?</h3>
        <p>
          Choose a city. The test runs now, on the reporter&apos;s setup, with only the timezone changed. The test&apos;s
          clock stays at the moment of the bug.
        </p>
        <div className="city-buttons">
          {record.cities.map((city) => {
            const outcome = runs[city.name]?.outcome;
            return (
              <button
                key={city.name}
                type="button"
                disabled={running !== null}
                aria-pressed={live?.city.name === city.name}
                className={outcome === "PASS" ? "pass" : outcome === "FAIL" ? "fail" : undefined}
                onClick={() => test(city)}
              >
                {city.name}
                <span>{running === city ? "Running" : outcome}</span>
              </button>
            );
          })}
        </div>
        <p className="city-result" role="status">
          {running
            ? `Running the test in ${running.name}'s timezone`
            : last &&
              `${last.city}${last.offset && `, ${last.offset}`}: ${last.outcome}, ${last.runs} live ${
                last.runs === 1 ? "run" : "runs"
              }, ${last.seconds} s each.${last.message && ` ${last.message}`}`}
        </p>
        {problem && (
          <p className="error" role="alert">
            {problem}
          </p>
        )}
      </div>
    </section>
  );
}
