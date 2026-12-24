package dev.niryatpath.rules.lambda;

import com.amazonaws.serverless.exceptions.ContainerInitializationException;
import com.amazonaws.serverless.proxy.model.AwsProxyResponse;
import com.amazonaws.serverless.proxy.model.HttpApiV2ProxyRequest;
import com.amazonaws.serverless.proxy.spring.SpringBootLambdaContainerHandler;
import com.amazonaws.services.lambda.runtime.Context;
import com.amazonaws.services.lambda.runtime.RequestStreamHandler;
import dev.niryatpath.rules.RulesEngineApplication;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import org.crac.Core;
import org.crac.Resource;

/**
 * Runs the unchanged Spring application inside AWS Lambda, without a web server.
 *
 * <p>Lambda SnapStart starts the function once, stores its memory and wakes every new instance from
 * that picture. The method {@link #beforeCheckpoint} uses the application a little before the
 * picture is taken. So the classes are loaded and the first real request is as fast as the next
 * ones.
 */
public final class LambdaHandler implements RequestStreamHandler, Resource {

    private static final SpringBootLambdaContainerHandler<HttpApiV2ProxyRequest, AwsProxyResponse>
            APPLICATION = start();

    private static final String WARM_UP =
            """
            {"version": "2.0", "rawPath": "/v1/origin/rules/610910", "rawQueryString": "",
             "headers": {"accept": "application/json"}, "isBase64Encoded": false,
             "requestContext": {"stage": "$default", "http":
               {"method": "GET", "path": "/v1/origin/rules/610910", "protocol": "HTTP/1.1", "sourceIp": "127.0.0.1"}}}
            """;

    public LambdaHandler() {
        Core.getGlobalContext().register(this);
    }

    private static SpringBootLambdaContainerHandler<HttpApiV2ProxyRequest, AwsProxyResponse>
            start() {
        try {
            return SpringBootLambdaContainerHandler.getHttpApiV2ProxyHandler(
                    RulesEngineApplication.class, "lambda");
        } catch (ContainerInitializationException problem) {
            throw new IllegalStateException("The application did not start.", problem);
        }
    }

    @Override
    public void handleRequest(InputStream request, OutputStream response, Context context)
            throws IOException {
        APPLICATION.proxyStream(request, response, context);
    }

    @Override
    public void beforeCheckpoint(org.crac.Context<? extends Resource> context) throws IOException {
        for (int round = 0; round < 20; round++) {
            InputStream request =
                    new ByteArrayInputStream(WARM_UP.getBytes(StandardCharsets.UTF_8));
            APPLICATION.proxyStream(request, new ByteArrayOutputStream(), null);
        }
    }

    @Override
    public void afterRestore(org.crac.Context<? extends Resource> context) {
        // The engine keeps no connections and no random numbers, so nothing has to be renewed.
    }
}
