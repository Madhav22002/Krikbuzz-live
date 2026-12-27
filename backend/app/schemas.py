import uuid

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = Field(min_length=1, max_length=255)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    id: uuid.UUID
    email: EmailStr
    name: str
    role: str


class AuthResponse(BaseModel):
    token: str
    user: UserOut


class MatchOut(BaseModel):
    id: str
    name: str
    format: str
    status: str
    cycle: int
    team_a: str
    team_b: str
    innings: int
    runs: int
    wickets: int
    overs: str
    run_rate: float
    result: str | None = None
    winner: str | None = None
    stage: str | None = None
    feed_paused: bool = False


class BallOut(BaseModel):
    type: str = "ball"
    seq: int
    cycle: int
    innings: int
    over: int
    ball_in_over: int
    batter: str | None
    bowler: str | None
    runs_off_bat: int
    extras: int
    extra_type: str
    is_legal: bool
    wicket: bool
    wicket_type: str | None
    runs: int
    wickets: int
    overs: str
    run_rate: float
    commentary: str | None = None


class BallsResponse(BaseModel):
    balls: list[BallOut]


class SimulateResponse(BaseModel):
    status: str
    match_id: str


class AdminStatusOut(BaseModel):
    simulator_running: bool
    simulator_paused: bool
    match_id: str
    match_status: str


class AdminUserOut(BaseModel):
    id: uuid.UUID
    email: EmailStr
    name: str
    role: str
    banned: bool = False
    timeout_until: datetime | None = None


class AdminTimeoutRequest(BaseModel):
    minutes: int = Field(default=15, ge=1, le=1440)


class AdminUsersResponse(BaseModel):
    users: list[AdminUserOut]


class AdminPredictionRow(BaseModel):
    user_id: str
    name: str
    cycle: int
    innings: int
    over: int
    bucket: str
    points: int | None


class AdminPredictionsResponse(BaseModel):
    predictions: list[AdminPredictionRow]


class AdminChatDeleteResponse(BaseModel):
    status: str
    id: str


class PredictionRequest(BaseModel):
    innings: int = Field(ge=1, le=2)
    over: int = Field(ge=0, le=19)
    bucket: str


class PredictionOut(BaseModel):
    innings: int
    over: int
    bucket: str
    points: int | None


class PredictionHistoryRow(BaseModel):
    cycle: int
    innings: int
    over: int
    bucket: str
    points: int | None


class PredictionHistoryResponse(BaseModel):
    predictions: list[PredictionHistoryRow]


class LeaderboardRow(BaseModel):
    user_id: str
    name: str
    points: int


class LeaderboardResponse(BaseModel):
    leaderboard: list[LeaderboardRow]


class ChatRequest(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class ChatOut(BaseModel):
    id: str
    user: str
    text: str


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class AskVoiceRequest(BaseModel):
    mime_type: str = Field(min_length=3, max_length=64)
    audio_base64: str = Field(min_length=8, max_length=2_000_000)


class AskResponse(BaseModel):
    answer: str


class AskVoiceResponse(BaseModel):
    question: str
    answer: str


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=255)
    auth: str = Field(min_length=1, max_length=255)


class PushSubscribeRequest(BaseModel):
    endpoint: str = Field(min_length=8, max_length=2048)
    keys: PushKeys


class PushUnsubscribeRequest(BaseModel):
    endpoint: str = Field(min_length=8, max_length=2048)


class PushPublicKeyResponse(BaseModel):
    public_key: str


class InningsSummaryOut(BaseModel):
    cycle: int
    innings: int
    summary: str
    highlights: list[str]


class InningsSummariesResponse(BaseModel):
    summaries: list[InningsSummaryOut]

