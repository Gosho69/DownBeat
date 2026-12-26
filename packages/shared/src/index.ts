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
export type Mix = Schemas['MixOut'];
export type MixSummary = Schemas['MixSummaryOut'];
export type MixPlan = Schemas['PlanOut'];
export type Ramp = Schemas['RampOut'];
export type DjSet = Schemas['SetOut']; // Set is taken by JavaScript
export type DjSetSummary = Schemas['SetSummaryOut'];
export type Transition = Schemas['TransitionOut'];
export type TransitionOption = Schemas['OptionOut'];
export type Genre = NonNullable<
  NonNullable<operations['upload_track_tracks_post']['parameters']['query']>['genre']
>;
export type Connection = Schemas['ConnectionOut'];
export type Service = Connection['service'];
export type Playlist = Schemas['PlaylistOut'];
export type PlaylistSong = Schemas['PlaylistSongOut'];
export type PlaylistSongs = Schemas['PlaylistSongsOut'];
