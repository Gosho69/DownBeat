// Types shared by the web and mobile apps. api.ts is generated from FastAPI by `make api-types`.
// This file gives the ones we use short names.
import type { components, operations } from './api';

type Schemas = components['schemas'];

export type User = Schemas['UserOut'];
export type Track = Schemas['TrackOut'];
export type Section = Schemas['SectionOut'];
export type Analysis = Schemas['AnalysisOut'];
export type Crate = Schemas['CrateOut'];
export type Match = Schemas['MatchOut'];
export type Genre = NonNullable<
  NonNullable<operations['upload_track_tracks_post']['parameters']['query']>['genre']
>;
