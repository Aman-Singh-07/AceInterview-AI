document.addEventListener("DOMContentLoaded", () => {
    
    const progressBars = document.querySelectorAll(".circular-progress");
    
    progressBars.forEach(bar => {
        const targetScore = parseInt(bar.getAttribute("data-score"));
        let currentScore = 0;
        
        // Determine color based on score thresholds
        let color = "#DA1E28"; // Danger/Red
        if (targetScore >= 90) color = "#24A148"; // Success/Green
        else if (targetScore >= 75) color = "#0F62FE"; // Primary/Blue
        else if (targetScore >= 60) color = "#F1C21B"; // Warning/Yellow

        // Animate the circle filling up
        const speed = 20; // ms per tick
        
        const progress = setInterval(() => {
            currentScore++;
            // Calculate degrees for conic-gradient (3.6 degrees per 1%)
            bar.style.background = `conic-gradient(${color} ${currentScore * 3.6}deg, #334155 0deg)`;
            
            if (currentScore >= targetScore) {
                clearInterval(progress);
            }
        }, speed);
    });

});