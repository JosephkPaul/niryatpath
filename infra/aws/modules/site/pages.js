// Every address of the app is the same page, because the router runs in the browser. Only files have a dot in their name.
function handler(event) {
    var request = event.request;
    if (!request.uri.split('/').pop().includes('.')) {
        request.uri = '/index.html';
    }
    return request;
}
