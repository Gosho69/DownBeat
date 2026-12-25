"""What a user likes, as one vector that can be compared with the songs."""

import numpy as np
from pgvector.sqlalchemy import Vector
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from downbeat.db.models import Swipe, TrackEmbedding, User

SKIPPED = 0.5  # a skip says less than a like: the song may be fine, only not now


def taste_of(db: Session, user: User) -> np.ndarray | None:
    """The average of the liked songs, minus half the average of the skipped ones.

    None if the user likes nothing yet, or if the liked songs have no embedding.
    """
    query = (
        select(Swipe.liked, func.avg(TrackEmbedding.embedding, type_=Vector))
        .join(TrackEmbedding, TrackEmbedding.track_id == Swipe.track_id)
        .where(Swipe.user_id == user.id)
        .group_by(Swipe.liked)
    )
    average = {liked: np.array(embedding) for liked, embedding in db.execute(query)}
    if True not in average:
        return None
    return average[True] - SKIPPED * average.get(False, 0)
