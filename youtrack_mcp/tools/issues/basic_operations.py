"""
YouTrack Issue Basic Operations Module.

This module contains the core CRUD (Create, Read, Update, Delete) operations for YouTrack issues:
- Issue retrieval with comprehensive field data
- Issue search using YouTrack query language
- Issue creation with project validation
- Issue updates for summary and description
- Comment addition to issues

These functions form the foundation of issue management and are used by other modules
for building more complex workflows and operations.
"""

import json
import logging
from typing import Any, Dict, Optional

from youtrack_mcp.mcp_wrappers import sync_wrapper
from youtrack_mcp.utils import format_json_response

logger = logging.getLogger(__name__)


class BasicOperations:
    """Core CRUD operations for YouTrack issues."""

    VCS_CHANGE_FIELDS = "id,date,version,text,urls,files,userName,author(login,name)"
    ACTIVITY_FIELDS = (
        "id,timestamp,author(login,name),category(id),field(id,name),targetMember,"
        "target(id,idReadable,summary,text),added,removed"
    )

    def __init__(self, issues_api, projects_api):
        """Initialize with API clients."""
        self.issues_api = issues_api
        self.projects_api = projects_api
        self.client = issues_api.client  # Direct access for complex queries

    @sync_wrapper
    def get_issue(self, issue_id: str) -> str:
        """
        Get information about a specific issue.

        FORMAT: get_issue(issue_id="DEMO-123")

        Args:
            issue_id: The issue identifier (e.g., "DEMO-123", "PROJECT-456")

        Returns:
            JSON string with issue information
        """
        try:
            # First try to get the issue data with explicit fields
            fields = "id,idReadable,summary,description,created,updated,project(id,name,shortName),reporter(id,login,name),assignee(id,login,name),customFields(id,name,value)"
            raw_issue = self.client.get(f"issues/{issue_id}?fields={fields}")

            # If we got a minimal response, enhance it with default values
            if (
                isinstance(raw_issue, dict)
                and raw_issue.get("$type") == "Issue"
                and "summary" not in raw_issue
            ):
                raw_issue["summary"] = (
                    f"Issue {issue_id}"  # Provide a default summary
                )

            # Return the raw issue data directly - avoid model validation issues
            return format_json_response(raw_issue)

        except Exception as e:
            logger.exception(f"Error getting issue {issue_id}")
            return format_json_response({"error": str(e)})

    @sync_wrapper
    def search_issues(self, query: str, limit: int = 10) -> str:
        """
        Search for issues using YouTrack query language.

        FORMAT: search_issues(query="project: DEMO #Unresolved", limit=10)

        Args:
            query: YouTrack search query string
            limit: Maximum number of issues to return (default: 10)

        Returns:
            JSON string with matching issues
        """
        try:
            # Request with explicit fields to get complete data
            fields = "id,idReadable,summary,description,created,updated,project(id,name,shortName),reporter(id,login,name),assignee(id,login,name),customFields(id,name,value)"
            params = {"query": query, "$top": limit, "fields": fields}
            raw_issues = self.client.get("issues", params=params)

            # Return the raw issues data directly
            return format_json_response(raw_issues)

        except Exception as e:
            logger.exception(f"Error searching issues with query: {query}")
            return format_json_response({"error": str(e)})

    def _parse_custom_fields(self, custom_fields: Any) -> Optional[Dict[str, Any]]:
        """Normalize custom_fields from a dict or JSON string."""
        if custom_fields is None or custom_fields == "":
            return None
        if isinstance(custom_fields, str):
            try:
                custom_fields = json.loads(custom_fields)
            except json.JSONDecodeError as e:
                raise ValueError(f"custom_fields must be a JSON object: {e}") from e
        if not isinstance(custom_fields, dict):
            raise ValueError("custom_fields must be a JSON object / dictionary")
        return custom_fields

    def _custom_fields_payload(
        self, project_id: str, custom_fields: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Build YouTrack customFields array using existing field-type helpers."""
        field_objects = []
        for field_name, field_value in custom_fields.items():
            field_objects.append(
                self.issues_api._create_enhanced_field_object(
                    project_id, field_name, field_value
                )
            )
        return {"customFields": field_objects}

    @sync_wrapper
    def create_issue(
        self,
        project: str,
        summary: str,
        description: Optional[str] = None,
        custom_fields: Optional[Any] = None,
    ) -> str:
        """
        Create a new issue in YouTrack.

        FORMAT: create_issue(project="DEMO", summary="Bug in login", description="Users cannot log in", custom_fields={"Assignee": "admin", "Type": "Bug"})

        Args:
            project: The project identifier (e.g., "DEMO", "PROJECT")
            summary: The issue title/summary
            description: Optional detailed description of the issue
            custom_fields: Optional dict or JSON object of custom fields
                (e.g. Assignee, Type, State, Priority, Sprints)

        Returns:
            JSON string with the created issue information
        """
        try:
            logger.debug(
                f"Creating issue with: project={project}, summary={summary}, description={description}, custom_fields={custom_fields}"
            )

            # Validate required parameters
            if not project:
                return format_json_response(
                    {"error": "Project is required", "status": "error"}
                )
            if not summary:
                return format_json_response(
                    {"error": "Summary is required", "status": "error"}
                )

            # Check if project is a project ID or short name
            project_id = project
            if project and not project.startswith("0-"):
                # Try to get the project ID from the short name (e.g., "DEMO")
                try:
                    logger.info(f"Looking up project ID for: {project}")
                    project_obj = self.projects_api.get_project_by_name(project)
                    if project_obj:
                        logger.info(
                            f"Found project {project_obj.name} with ID {project_obj.id}"
                        )
                        project_id = project_obj.id
                    else:
                        logger.warning(f"Project not found: {project}")
                        return json.dumps(
                            {
                                "error": f"Project not found: {project}",
                                "status": "error",
                            }
                        )
                except Exception as e:
                    logger.warning(f"Error finding project: {str(e)}")
                    return json.dumps(
                        {
                            "error": f"Error finding project: {str(e)}",
                            "status": "error",
                        }
                    )

            logger.info(f"Creating issue in project {project_id}: {summary}")

            additional_fields = None
            try:
                parsed_fields = self._parse_custom_fields(custom_fields)
            except ValueError as e:
                return format_json_response({"error": str(e), "status": "error"})
            if parsed_fields:
                additional_fields = self._custom_fields_payload(
                    project_id, parsed_fields
                )

            # Call the API client to create the issue
            try:
                if additional_fields:
                    issue = self.issues_api.create_issue(
                        project_id, summary, description, additional_fields
                    )
                else:
                    issue = self.issues_api.create_issue(
                        project_id, summary, description
                    )

                # Check if we got an issue with an ID
                if isinstance(issue, dict) and issue.get("error"):
                    # Handle error returned as a dict
                    return format_json_response(issue)

                # Try to get full issue details right after creation
                if hasattr(issue, "id"):
                    try:
                        # Get the full issue details using issue ID
                        issue_id = issue.id
                        detailed_issue = self.issues_api.get_issue(issue_id)

                        if hasattr(detailed_issue, "model_dump"):
                            return format_json_response(
                                detailed_issue.model_dump()
                            )
                        else:
                            return format_json_response(detailed_issue)
                    except Exception as e:
                        logger.warning(
                            f"Could not retrieve detailed issue: {str(e)}"
                        )
                if hasattr(issue, "model_dump"):
                    return format_json_response(issue.model_dump())
                else:
                    return format_json_response(issue)
            except Exception as e:
                error_msg = str(e)
                if hasattr(e, "response") and e.response:
                    try:
                        # Try to get detailed error message from response
                        error_content = e.response.content.decode(
                            "utf-8", errors="replace"
                        )
                        error_msg = f"{error_msg} - {error_content}"
                    except Exception:
                        pass
                logger.error(f"API error creating issue: {error_msg}")
                return format_json_response(
                    {"error": error_msg, "status": "error"}
                )

        except Exception as e:
            logger.exception(f"Error creating issue in project {project}")
            return format_json_response({"error": str(e), "status": "error"})

    @sync_wrapper
    def update_issue(
        self,
        issue_id: str,
        summary: Optional[str] = None,
        description: Optional[str] = None,
        uses_markdown: Optional[bool] = None,
        additional_fields: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        Update an existing issue with new information.

        FORMAT: update_issue(issue_id="DEMO-123", summary="New title", description="Updated description", uses_markdown=True)

        Args:
            issue_id: The issue identifier (e.g., "DEMO-123", "PROJECT-456")
            summary: The new issue summary/title (optional)
            description: The new issue description (optional)
            uses_markdown: Whether the description uses Markdown (optional)
            additional_fields: Additional fields to update as dict (optional)

        Returns:
            JSON string with the updated issue details
        """
        try:
            result = self.issues_api.update_issue(
                issue_id=issue_id,
                summary=summary,
                description=description,
                uses_markdown=uses_markdown,
                additional_fields=additional_fields,
            )
            # Convert Issue object to dict if needed
            if hasattr(result, "model_dump"):
                result = result.model_dump()
            elif hasattr(result, "__dict__"):
                result = result.__dict__
            return format_json_response(result)
        except Exception as e:
            logger.exception(f"Error updating issue {issue_id}")
            return format_json_response({"error": str(e), "status": "error"})

    @sync_wrapper
    def add_comment(self, issue_id: str, text: str) -> str:
        """
        Add a comment to an issue.

        FORMAT: add_comment(issue_id="DEMO-123", text="This has been fixed")

        Args:
            issue_id: The issue identifier (e.g., "DEMO-123", "PROJECT-456")
            text: The text content of the comment to add

        Returns:
            JSON string with the result
        """
        try:
            result = self.issues_api.add_comment(issue_id, text)
            return format_json_response(result)
        except Exception as e:
            logger.exception(f"Error adding comment to issue {issue_id}")
            return format_json_response({"error": str(e)})

    @sync_wrapper
    def list_issue_activities(
        self,
        issue_id: str,
        categories: str,
        top: int = 50,
        skip: int = 0,
        reverse: bool = True,
        start: Optional[str] = None,
        end: Optional[str] = None,
        author: Optional[str] = None,
        fields: Optional[str] = None,
    ) -> str:
        """
        List the activity items of an issue (field changes, comments, VCS changes...).

        FORMAT: list_issue_activities(issue_id="DEMO-123", categories="CustomFieldCategory")

        YouTrack API: GET /api/issues/{issueID}/activities. The ``categories``
        parameter is mandatory there; see
        https://www.jetbrains.com/help/youtrack/devportal/api-entity-ActivityCategory.html

        Args:
            issue_id: The issue identifier (e.g., "DEMO-123")
            categories: Comma-separated ActivityCategory ids, such as
                CustomFieldCategory, CommentsCategory, VcsChangeCategory
            top: Maximum number of items to return
            skip: Number of items to skip
            reverse: Newest first when True
            start: Lower bound timestamp in epoch milliseconds
            end: Upper bound timestamp in epoch milliseconds
            author: Only activities by this user (login, id or "me")
            fields: Override for the ``fields`` query parameter

        Returns:
            JSON string with the activity items
        """
        try:
            params: Dict[str, Any] = {
                "categories": categories,
                "$top": int(top),
                "$skip": int(skip),
                "reverse": "true" if reverse else "false",
                "fields": fields or self.ACTIVITY_FIELDS,
            }
            if start is not None:
                params["start"] = str(start)
            if end is not None:
                params["end"] = str(end)
            if author is not None:
                params["author"] = str(author)

            items = self.client.get(f"issues/{issue_id}/activities", params=params)
            return format_json_response(items)
        except Exception as e:
            logger.exception(f"Error listing activities for issue {issue_id}")
            return format_json_response({"error": str(e)})

    @sync_wrapper
    def get_issue_vcs_changes(self, issue_id: str, limit: int = 50) -> str:
        """
        List the VCS changes (commits) linked to an issue.

        FORMAT: get_issue_vcs_changes(issue_id="DEMO-123", limit=20)

        YouTrack API: GET /api/issues/{issueID}/vcsChanges.

        Args:
            issue_id: The issue identifier (e.g., "DEMO-123")
            limit: Maximum number of changes to return

        Returns:
            JSON string with the VCS changes: commit hash (``version``),
            message (``text``), commit URLs, date and author
        """
        try:
            params = {"$top": int(limit), "fields": self.VCS_CHANGE_FIELDS}
            items = self.client.get(f"issues/{issue_id}/vcsChanges", params=params)
            return format_json_response(items)
        except Exception as e:
            logger.exception(f"Error getting VCS changes for issue {issue_id}")
            return format_json_response({"error": str(e)})

    def get_tool_definitions(self) -> Dict[str, Dict[str, Any]]:
        """Get tool definitions for basic operation functions."""
        return {
            "get_issue": {
                "description": "Get complete information about a YouTrack issue including custom fields and metadata. Returns comprehensive issue data with project, reporter, assignee, and custom field details. Example: get_issue(issue_id='DEMO-123')",
                "parameter_descriptions": {
                    "issue_id": "Issue identifier like 'DEMO-123' or 'PROJECT-456'"
                }
            },
            "search_issues": {
                "description": "Search for issues using YouTrack query syntax. Supports filters like project, status, assignee, and custom fields. Example: search_issues(query='project: DEMO #Unresolved', limit=5)",
                "parameter_descriptions": {
                    "query": "YouTrack search query string (e.g., 'project: DEMO', '#Unresolved', 'assignee: admin')",
                    "limit": "Maximum number of results to return (default: 10)"
                }
            },
            "create_issue": {
                "description": "Create a new issue in YouTrack with automatic project validation. Accepts both project short names (DEMO) and project IDs (0-1). Optional custom_fields for Assignee, Type, State, Priority, Sprints, etc. Example: create_issue(project='DEMO', summary='Bug in login', custom_fields={'Assignee':'admin','Type':'Bug'})",
                "parameter_descriptions": {
                    "project": "Project identifier (short name like 'DEMO' or ID like '0-1')",
                    "summary": "Issue title/summary (required)",
                    "description": "Detailed description of the issue (optional)",
                    "custom_fields": "Optional dictionary of custom fields, e.g. {\"Assignee\": \"admin\", \"Type\": \"Bug\", \"Priority\": \"Normal\"}",
                }
            },
            "update_issue": {
                "description": "Update an existing issue's summary, description, or additional fields. Supports Markdown formatting via uses_markdown. For custom fields use update_custom_fields. Example: update_issue(issue_id='DEMO-123', summary='Updated title', description='**Bold** text', uses_markdown=True)",
                "parameter_descriptions": {
                    "issue_id": "Issue identifier like 'DEMO-123' or 'PROJECT-456'",
                    "summary": "New issue summary/title (optional)",
                    "description": "New issue description - can include Markdown or HTML (optional)",
                    "uses_markdown": "Set to True to enable Markdown formatting, False for plain text (optional)",
                    "additional_fields": "Additional fields to update as dictionary (optional)"
                }
            },
            "add_comment": {
                "description": "Add a text comment to an issue. Comments are visible to all users with access to the issue. Example: add_comment(issue_id='DEMO-123', text='This has been fixed and tested')",
                "parameter_descriptions": {
                    "issue_id": "Issue identifier like 'DEMO-123' or 'PROJECT-456'",
                    "text": "Comment text content"
                }
            },
            "list_issue_activities": {
                "description": "List the activity items of an issue: who changed which field and when, comments, attachments, VCS changes. categories is mandatory (comma-separated ActivityCategory ids). Example: list_issue_activities(issue_id='DEMO-123', categories='CustomFieldCategory', top=20)",
                "parameter_descriptions": {
                    "issue_id": "Issue identifier like 'DEMO-123'",
                    "categories": "Comma-separated ActivityCategory ids, e.g. 'CustomFieldCategory', 'CommentsCategory', 'VcsChangeCategory'",
                    "top": "Maximum number of items (default: 50)",
                    "skip": "Number of items to skip (default: 0)",
                    "reverse": "Newest first when true (default: true)",
                    "start": "Lower bound timestamp in epoch milliseconds (optional)",
                    "end": "Upper bound timestamp in epoch milliseconds (optional)",
                    "author": "Only activities by this user: login, id or 'me' (optional)",
                    "fields": "Override for the fields query parameter (optional)"
                }
            },
            "get_issue_vcs_changes": {
                "description": "List the commits linked to an issue, with hash, message, URLs, date and author. Example: get_issue_vcs_changes(issue_id='DEMO-123', limit=20)",
                "parameter_descriptions": {
                    "issue_id": "Issue identifier like 'DEMO-123'",
                    "limit": "Maximum number of changes to return (default: 50)"
                }
            }
        } 