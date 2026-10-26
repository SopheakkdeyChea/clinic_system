class OptionalTrailingSlashMiddleware:
    """Let API clients call /api/v1/auth/login as well as /api/v1/auth/login/.

    Django would answer the slash-less URL with a redirect, which drops the body of a POST.
    The routes keep their trailing slash (and so does the OpenAPI schema); the slash is added here.
    """

    PREFIXES = ("/api/v1/", "/health")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path_info
        if path.startswith(self.PREFIXES) and not path.endswith("/"):
            request.path_info = path + "/"
        return self.get_response(request)
