// The function only sees CloudFront. For its sign-in limits it needs the address of the visitor.
function handler(event) {
    var request = event.request;
    request.headers['x-viewer-ip'] = { value: event.viewer.ip };
    return request;
}
