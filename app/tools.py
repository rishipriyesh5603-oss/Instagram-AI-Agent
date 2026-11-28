from datetime import datetime

from app.rag import search_knowledge as rag_search


def get_current_time():
    """Get the current date and time."""

    return datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )


def get_social_media_info():
    """Get information about what this AI agent can do."""

    return """
    I can help users with:

    - General questions
    - Customer support
    - Product and service information
    - Frequently asked questions
    - Social media conversations
    - Business information
    """


def search_knowledge(query: str):
    """
    Search the semantic knowledge base
    for relevant business information.
    """

    return rag_search(query)